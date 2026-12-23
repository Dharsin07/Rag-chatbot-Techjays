import hashlib
import logging
from langchain_core.documents import Document
from chromadb import PersistentClient

from .embedding_backends import get_embeddings_for_backend
from .rag_store import get_vectorstore_for_backend, collection_name_for_backend, user_chroma_dir
from .models import KnowledgeFile

logger = logging.getLogger(__name__)

BACKENDS = ["openai", "google", "ollama", "huggingface"]


def _content_fingerprint(text: str) -> str:
    normalized = " ".join((text or "").split()).lower()
    return hashlib.md5(normalized.encode("utf-8")).hexdigest()


def _active_source_names(user):
    """Return set of original filenames currently tracked in KnowledgeFile for this user."""
    return set(
        KnowledgeFile.objects.filter(user=user).values_list("original_name", flat=True)
    )


def list_existing_backends(user_id: int):
    """List existing embedding backends that have indexed documents."""
    client = PersistentClient(path=user_chroma_dir(user_id))
    existing = {c.name for c in client.list_collections()}
    out = []
    for b in BACKENDS:
        if collection_name_for_backend(b) in existing:
            out.append(b)
    return out


def retrieve_merged(user, query: str, k_per_backend=15, k_total=8, max_distance=0.62):
    """
    Retrieve documents from all available backend collections.
    Filters to active KnowledgeFile records, deduplicates chunk contents,
    and returns the top k_total unique chunks sorted by distance.
    """
    merged = []
    seen_hashes = set()
    active_sources = _active_source_names(user)
    if not active_sources:
        logger.info(f"Retrieval: user={user.id} has no active KnowledgeFile records")
        return []

    backends_checked = list_existing_backends(user.id)
    logger.info(
        f"Retrieval: user={user.id}, query_preview={query[:80]!r}, "
        f"backends_available={backends_checked}, active_sources={len(active_sources)}, "
        f"max_distance={max_distance}"
    )

    for backend in backends_checked:
        try:
            emb = get_embeddings_for_backend(user, backend)
        except Exception as e:
            logger.warning(f"Failed to get embeddings for backend {backend}: {e}")
            continue

        try:
            vs = get_vectorstore_for_backend(user.id, backend, emb)
            docs_scores = vs.similarity_search_with_score(query, k=k_per_backend)
            retrieved_count = 0

            for d, score in docs_scores:
                score = float(score)
                source = d.metadata.get("source")
                if source and source not in active_sources:
                    continue

                if max_distance is not None and score > max_distance:
                    logger.debug(f"Skipping doc src={source} score={score:.4f} > max_distance={max_distance}")
                    continue

                fp = _content_fingerprint(d.page_content)
                if fp in seen_hashes:
                    continue
                seen_hashes.add(fp)

                d.metadata["kb_backend"] = backend
                d.metadata["score"] = score
                merged.append(d)
                retrieved_count += 1

            logger.info(
                f"Backend {backend}: kept {retrieved_count} unique doc(s) "
                f"(raw={len(docs_scores)}, top_score={docs_scores[0][1] if docs_scores else 'n/a'})"
            )

        except Exception as e:
            logger.warning(f"Retrieval error for backend {backend}: {e}")
            continue

    merged.sort(key=lambda d: d.metadata.get("score", 1e9))
    result = merged[:k_total]
    logger.info(
        f"Final retrieval result: {len(result)} doc(s) "
        f"{[(d.metadata.get('source'), d.metadata.get('page'), round(d.metadata.get('score', 0), 3)) for d in result]}"
    )

    return result


def retrieve_document_overview(user, max_chunks: int = 8):
    """
    Fetch representative unique chunks from each active uploaded document
    for summarization, overview, and topic questions where semantic search
    against meta-queries like 'summarize this document' scores poorly.
    Prioritizes early pages (intro/title/abstract) plus evenly spaced body chunks.
    """
    active_sources = _active_source_names(user)
    if not active_sources:
        return []

    client = PersistentClient(path=user_chroma_dir(user.id))
    backends_checked = list_existing_backends(user.id)
    by_source = {}
    seen_hashes = set()

    for backend in backends_checked:
        col_name = collection_name_for_backend(backend)
        try:
            col = client.get_collection(col_name)
            data = col.get(include=["documents", "metadatas"])
        except Exception as e:
            logger.warning(f"Overview fetch error for backend {backend}: {e}")
            continue

        documents = data.get("documents") or []
        metadatas = data.get("metadatas") or []

        for text, meta in zip(documents, metadatas):
            if not text or not meta:
                continue
            source = meta.get("source")
            if source not in active_sources:
                continue
            fp = _content_fingerprint(text)
            if fp in seen_hashes:
                continue
            seen_hashes.add(fp)

            m = dict(meta)
            m["kb_backend"] = backend
            m["score"] = 0.0
            by_source.setdefault(source, []).append(Document(page_content=text, metadata=m))

    if not by_source:
        return []

    # Sort each document's chunks by (page, chunk_index) and sample early + spread chunks
    per_source_quota = max(2, max_chunks // len(by_source))
    selected = []
    for source in sorted(by_source.keys()):
        chunks = by_source[source]
        chunks.sort(key=lambda d: (d.metadata.get("page", 0), d.metadata.get("chunk_index", 0)))

        if len(chunks) <= per_source_quota:
            selected.extend(chunks)
        else:
            # Always take the first chunks (title/intro), then sample across the rest
            early_count = min(2, per_source_quota)
            chosen = list(chunks[:early_count])
            remaining_quota = per_source_quota - early_count
            rest = chunks[early_count:]
            # Avoid the very last tail which in Wikipedia/PDFs is often references/citations
            usable_end = max(1, int(len(rest) * 0.8))
            body = rest[:usable_end]
            if remaining_quota > 0 and body:
                step = max(1, len(body) // remaining_quota)
                for idx in range(0, len(body), step):
                    if len(chosen) >= per_source_quota:
                        break
                    chosen.append(body[idx])
            selected.extend(chosen)

    result = selected[:max_chunks]
    logger.info(
        f"Overview retrieval: user={user.id}, returned {len(result)} representative chunk(s) "
        f"from {len(by_source)} source(s)"
    )
    return result
