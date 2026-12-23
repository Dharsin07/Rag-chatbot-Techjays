from .models import LLMSettings
from .crypto import decrypt_str

EMBED_DEFAULTS = {
    "openai": ("text-embedding-3-small", 1536),
    "google": ("text-embedding-004", None),
    "ollama": ("nomic-embed-text", 768),
    "huggingface": ("sentence-transformers/all-MiniLM-L6-v2", 384),  # Default HF model with dims
}

def get_embeddings_for_backend(user, backend: str):
    """
    Get embeddings for a specific backend.
    Used during document upload to ingest files with the right embedding model.
    """
    cfg, _ = LLMSettings.objects.get_or_create(user=user)

    if backend == "huggingface":
        from .hf_embeddings_provider import get_hf_embeddings
        embedding_model = getattr(cfg, 'embedding_model', EMBED_DEFAULTS["huggingface"][0])
        return get_hf_embeddings(embedding_model)

    if backend == "openai":
        from langchain_openai import OpenAIEmbeddings
        key = decrypt_str(cfg.openai_api_key_enc)
        if not key:
            raise ValueError("Missing OpenAI API key (needed to search OpenAI-embedded knowledge).")
        model, _dim = EMBED_DEFAULTS["openai"]
        return OpenAIEmbeddings(model=model, api_key=key)

    if backend == "google":
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
        key = decrypt_str(cfg.google_api_key_enc)
        if not key:
            raise ValueError("Missing Google API key (needed to search Google-embedded knowledge).")
        model, _dim = EMBED_DEFAULTS["google"]
        return GoogleGenerativeAIEmbeddings(model=model, google_api_key=key)

    if backend == "ollama":
        from langchain_ollama import OllamaEmbeddings
        base_url = (cfg.ollama_base_url or "http://localhost:11434").strip()
        model, _dim = EMBED_DEFAULTS["ollama"]
        return OllamaEmbeddings(model=model, base_url=base_url)

    raise ValueError(f"Unknown embedding backend: {backend}")
