import json
import logging
import os
import re
from pathlib import Path
from dotenv import load_dotenv
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import StreamingHttpResponse
from django.views.decorators.http import require_POST

from .models import LLMSettings, Chat, Message, KnowledgeFile
from .crypto import decrypt_str
from .multi_retriever import retrieve_merged, retrieve_document_overview
from .rag_verifier import (
    verify_answer_grounding,
    NOT_FOUND_MESSAGE,
)
from .retrieval_config import get_config_for_strictness

from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_openai import ChatOpenAI

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = "You are a helpful assistant."

# Stricter system prompt for document-based Q&A
DOCUMENT_SYSTEM_PROMPT = """You are a helpful assistant answering questions based on provided documents.

IMPORTANT RULES:
1. Answer ONLY using the provided document context.
2. Never use external knowledge to fill gaps.
3. If the requested information is not in the documents, say: "The requested information was not found in the uploaded document."
4. Never invent facts, names, dates, numbers, or citations.
5. Always cite your sources using the document name and page number (e.g., filename.pdf, p.1) shown in the context.
6. Be clear, concise, and accurate."""

SUMMARY_PATTERNS = re.compile(
    r"\b("
    r"summari[sz]e|summary|overview|tl;?dr|gist|abstract|"
    r"explain\w*\s+(?:about\s+)?(?:the\s+|this\s+)?doc(?:ument)?s?|"
    r"what\s+is\s+(?:the\s+|this\s+)?(?:doc(?:ument)?|pdf|file)\s+about|"
    r"what\s+(?:are|is)\s+(?:the\s+)?(?:topic|topics|subject|main\s+idea|main\s+points?|key\s+points?|key\s+takeaways?)|"
    r"topic\s+name\s*(?:about|of|in)?\s*(?:the\s+|this\s+)?doc(?:ument)?|"
    r"describe\s+(?:the\s+|this\s+)?doc(?:ument)?|"
    r"about\s+(?:the\s+|this\s+)?doc(?:ument)?"
    r")\b",
    re.IGNORECASE,
)

FOLLOWUP_PRONOUNS = re.compile(
    r"\b(it|its|he|his|him|she|her|hers|they|their|them|this|that|these|those|above|same|more|else|further|elaborate)\b",
    re.IGNORECASE,
)


def _is_summary_query(prompt: str) -> bool:
    return bool(SUMMARY_PATTERNS.search(prompt or ""))


def _is_followup_query(prompt: str) -> bool:
    words = (prompt or "").strip().split()
    if len(words) <= 6 and FOLLOWUP_PRONOUNS.search(prompt or ""):
        return True
    lower = (prompt or "").strip().lower()
    return lower.startswith(("who was ", "what about ", "tell me more", "and ", "why did ", "how did ", "when did ", "where did "))


def sse(event: str, data: str) -> str:
    return f"event: {event}\ndata: {data}\n\n"


def _format_source_label(d) -> str:
    src = d.metadata.get("source", "unknown")
    page = d.metadata.get("page", None)
    if page is not None and str(src).lower().endswith(".pdf"):
        return f"{src} (p.{int(page) + 1})"
    return f"{src}"


@login_required
@require_POST
def chat_stream_api(request):
    """
    Stream-based chat API with hallucination prevention.

    Flow:
    1. Verify document availability from authenticated backend KnowledgeFile records
    2. Retrieve relevant documents (or representative overview chunks for summaries)
    3. If user has documents, enforce strict grounding
    4. Stream LLM response with clean conversation history
    5. Verify answer is grounded in context
    6. Emit fallback event if grounding fails
    """
    def generate():
        chat = None
        assistant_text = ""

        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
            chat_id = payload.get("chat_id")
            prompt = (payload.get("message") or "").strip()

            if not prompt:
                yield sse("error", json.dumps({"error": "Empty message"}))
                return

            # Authoritative backend check — never trust frontend has_documents flag
            user_has_documents = KnowledgeFile.objects.filter(user=request.user).exists()

            # Create or get chat
            if chat_id:
                chat = Chat.objects.get(id=chat_id, user=request.user)
            else:
                chat = Chat.objects.create(user=request.user, title="New chat")

            # Load prior conversation history from DB BEFORE creating the current message
            prior_messages = list(
                chat.messages.order_by("-created_at", "-id")[:10]
            )
            prior_messages.reverse()
            last_user_msg = ""
            for pm in reversed(prior_messages):
                if pm.role == "user" and pm.content.strip():
                    last_user_msg = pm.content.strip()
                    break

            Message.objects.create(chat=chat, role="user", content=prompt)

            if chat.title == "New chat":
                chat.title = (prompt[:60] + "...") if len(prompt) > 60 else prompt
                chat.save(update_fields=["title", "updated_at"])
            else:
                chat.save(update_fields=["updated_at"])

            # Retrieve documents if the user has uploaded documents
            is_summary = False
            docs = []
            if user_has_documents:
                is_summary = _is_summary_query(prompt)
                retrieval_config = get_config_for_strictness("default")

                if is_summary:
                    docs = retrieve_document_overview(
                        request.user,
                        max_chunks=retrieval_config.k_total,
                    )
                else:
                    docs = retrieve_merged(
                        request.user,
                        prompt,
                        k_per_backend=retrieval_config.k_per_backend,
                        k_total=retrieval_config.k_total,
                        max_distance=retrieval_config.max_distance,
                    )

                    # Contextualize short/referential follow-up queries with prior turn
                    if last_user_msg and (_is_followup_query(prompt) or not docs):
                        contextual_query = f"{last_user_msg} {prompt}"
                        ctx_docs = retrieve_merged(
                            request.user,
                            contextual_query,
                            k_per_backend=retrieval_config.k_per_backend,
                            k_total=retrieval_config.k_total,
                            max_distance=retrieval_config.max_distance,
                        )
                        if ctx_docs:
                            merged_by_key = {}
                            for d in docs + ctx_docs:
                                key = (d.metadata.get("source"), d.metadata.get("page"), d.page_content[:120])
                                prev = merged_by_key.get(key)
                                if prev is None or d.metadata.get("score", 1e9) < prev.metadata.get("score", 1e9):
                                    merged_by_key[key] = d
                            docs = sorted(
                                merged_by_key.values(),
                                key=lambda d: d.metadata.get("score", 1e9),
                            )[:retrieval_config.k_total]

            # Extract unique sources from retrieved docs
            sources, seen = [], set()
            for d in docs:
                src_name = d.metadata.get("source", "unknown")
                page = d.metadata.get("page", None)
                if not str(src_name).lower().endswith(".pdf"):
                    page = None
                key = (src_name, page)
                if key in seen:
                    continue
                seen.add(key)
                sources.append({
                    "source": src_name,
                    "page": page,
                    "score": d.metadata.get("score", None),
                })

            yield sse("sources", json.dumps({"sources": sources}))

            # Log critical information for debugging
            logger.info(
                f"Chat request: user={request.user.id}, user_has_documents={user_has_documents}, "
                f"is_summary={is_summary}, docs_retrieved={len(docs)}, prompt_preview={prompt[:100]!r}"
            )

            # If user has uploaded documents but no relevant chunks passed retrieval threshold,
            # return NOT_FOUND_MESSAGE strictly instead of falling back to generic knowledge.
            if user_has_documents and not docs:
                yield sse("start", json.dumps({"ok": True, "chat_id": chat.id}))
                assistant_text = NOT_FOUND_MESSAGE
                yield sse("token", json.dumps({"token": assistant_text}))
                Message.objects.create(
                    chat=chat,
                    role="assistant",
                    content=assistant_text,
                    is_partial=False,
                )
                chat.save(update_fields=["updated_at"])
                yield sse("done", json.dumps({"ok": True, "chat_id": chat.id}))
                return

            # Build context for LLM (1-indexed page numbers for PDFs to match frontend)
            context = ""
            if docs:
                context = "\n\n".join(
                    [
                        f"[{i+1}] {_format_source_label(d)}\n{d.page_content}"
                        for i, d in enumerate(docs)
                    ]
                )

            # Get LLM configuration
            cfg, _ = LLMSettings.objects.get_or_create(
                user=request.user,
                defaults={
                    "provider": "groq",
                    "model": "openai/gpt-oss-120b",
                    "temperature": 0.1,
                    "embedding_backend": "huggingface",
                    "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
                }
            )

            # Ensure low temperature for factual accuracy when using documents
            temperature = min(cfg.temperature, 0.1) if user_has_documents else cfg.temperature

            # Choose system prompt and combine context into a single SystemMessage
            if user_has_documents and docs:
                has_document_context = True
                combined_system = (
                    f"{DOCUMENT_SYSTEM_PROMPT}\n\n"
                    f"Use ONLY the following document context:\n\n{context}"
                )
                logger.info(
                    f"Using DOCUMENT_SYSTEM_PROMPT with {len(docs)} chunk(s) "
                    f"({len(context)} chars)"
                )
            else:
                has_document_context = False
                combined_system = SYSTEM_PROMPT
                logger.info("Using GENERIC SYSTEM_PROMPT (no documents uploaded)")

            # Build messages
            messages = [SystemMessage(content=combined_system)]

            # Add clean conversation history from DB (no duplicate current prompt)
            for pm in prior_messages:
                if not pm.content or not pm.content.strip():
                    continue
                if pm.role == "user":
                    messages.append(HumanMessage(content=pm.content))
                elif pm.role == "assistant":
                    messages.append(AIMessage(content=pm.content))

            messages.append(HumanMessage(content=prompt))

            # Initialize LLM
            provider = cfg.provider
            model = cfg.model

            if provider == "groq":
                api_key = decrypt_str(cfg.groq_api_key_enc) if cfg.groq_api_key_enc else ""

                if not api_key:
                    env_path = Path(settings.BASE_DIR).parent.parent / ".env"
                    load_dotenv(env_path)
                    env_key = os.getenv("GROQ_API_KEY", "").strip()
                    if env_key:
                        from .crypto import encrypt_str
                        cfg.groq_api_key_enc = encrypt_str(env_key)
                        cfg.save(update_fields=["groq_api_key_enc"])
                        api_key = env_key

                if not api_key:
                    raise ValueError("Groq API key is missing. Add it in Settings or .env file.")
                from .groq_provider import get_groq_llm
                llm = get_groq_llm(api_key, model or "openai/gpt-oss-120b", temperature, streaming=True)

            elif provider == "openai":
                api_key = decrypt_str(cfg.openai_api_key_enc)
                if not api_key:
                    raise ValueError("OpenAI API key is missing. Add it in Settings.")
                llm = ChatOpenAI(
                    model=model,
                    temperature=temperature,
                    streaming=True,
                    api_key=api_key
                )

            elif provider == "google":
                api_key = decrypt_str(cfg.google_api_key_enc)
                if not api_key:
                    raise ValueError("Google API key is missing. Add it in Settings.")
                from langchain_google_genai import ChatGoogleGenerativeAI
                llm = ChatGoogleGenerativeAI(
                    model=model,
                    temperature=temperature,
                    google_api_key=api_key,
                    streaming=True
                )

            elif provider == "ollama":
                from langchain_ollama import ChatOllama
                llm = ChatOllama(
                    model=model,
                    temperature=temperature,
                    base_url=(cfg.ollama_base_url or "http://localhost:11434"),
                    streaming=True
                )
            else:
                raise ValueError(f"Unknown provider: {provider}")

            yield sse("start", json.dumps({"ok": True, "chat_id": chat.id}))

            # Stream LLM response
            for chunk in llm.stream(messages):
                token = chunk.content or ""
                if token:
                    assistant_text += token
                    yield sse("token", json.dumps({"token": token}))

            # Verify grounding if documents were provided
            if has_document_context and user_has_documents:
                grounding_check = verify_answer_grounding(
                    assistant_text,
                    docs,
                    prompt,
                    is_summary=is_summary,
                )

                if not grounding_check.get("is_grounded", False):
                    logger.warning(
                        f"Answer failed grounding check: {grounding_check.get('reasoning', 'unknown')}"
                    )
                    fallback_msg = NOT_FOUND_MESSAGE
                    yield sse("fallback", json.dumps({
                        "reason": grounding_check.get("reasoning", "not grounded"),
                        "message": fallback_msg,
                    }))
                    assistant_text = fallback_msg
                elif NOT_FOUND_MESSAGE.lower() in assistant_text.lower():
                    # Clear any weak/irrelevant sources shown beneath a refusal answer
                    yield sse("fallback", json.dumps({
                        "reason": "not found in document",
                        "message": assistant_text,
                    }))

            # Save message
            Message.objects.create(
                chat=chat,
                role="assistant",
                content=assistant_text,
                is_partial=False
            )
            chat.save(update_fields=["updated_at"])
            yield sse("done", json.dumps({"ok": True, "chat_id": chat.id}))

        except GeneratorExit:
            if chat and assistant_text.strip():
                Message.objects.create(
                    chat=chat,
                    role="assistant",
                    content=assistant_text,
                    is_partial=True
                )
                chat.save(update_fields=["updated_at"])
            raise

        except Exception as e:
            logger.exception("Error in chat_stream_api")
            yield sse("error", json.dumps({"error": str(e)}))

    resp = StreamingHttpResponse(
        generate(),
        content_type="text/event-stream; charset=utf-8"
    )
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp
