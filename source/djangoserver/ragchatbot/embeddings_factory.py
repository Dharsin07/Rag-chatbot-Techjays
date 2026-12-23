from .models import LLMSettings
from .crypto import decrypt_str

DEFAULTS = {
    "openai": "text-embedding-3-small",  
    "google": "text-embedding-004",       
    "ollama": "nomic-embed-text",
    "huggingface": "sentence-transformers/all-MiniLM-L6-v2",  # Default HF model
}

def get_embeddings_for_user(user):
    """
    Get embeddings for a user based on their settings.
    Defaults to Hugging Face (local, no API key needed).
    """
    cfg, _ = LLMSettings.objects.get_or_create(user=user, defaults={
        "provider": "groq",  # LLM provider
        "model": "openai/gpt-oss-120b",  # Groq model
        "temperature": 0.1,
        "embedding_backend": "huggingface",  # Embedding backend
        "embedding_model": DEFAULTS["huggingface"],
    })

    # Get embedding backend (independent from LLM provider)
    embedding_backend = getattr(cfg, 'embedding_backend', 'huggingface')
    embedding_model = getattr(cfg, 'embedding_model', DEFAULTS.get(embedding_backend, ""))
    
    # Hugging Face (local, no API key needed) - DEFAULT
    if embedding_backend == "huggingface":
        from .hf_embeddings_provider import get_hf_embeddings
        return get_hf_embeddings(embedding_model or DEFAULTS["huggingface"])
    
    # OpenAI embeddings
    if embedding_backend == "openai":
        from langchain_openai import OpenAIEmbeddings
        api_key = decrypt_str(cfg.openai_api_key_enc)
        if not api_key:
            raise ValueError("Missing OpenAI API key. Add it in Settings.")
        return OpenAIEmbeddings(model=DEFAULTS["openai"], api_key=api_key)

    # Google embeddings
    if embedding_backend == "google":
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
        api_key = decrypt_str(cfg.google_api_key_enc)
        if not api_key:
            raise ValueError("Missing Google API key. Add it in Settings.")
        return GoogleGenerativeAIEmbeddings(model=DEFAULTS["google"], google_api_key=api_key)

    # Ollama embeddings
    if embedding_backend == "ollama":
        from langchain_ollama import OllamaEmbeddings
        base_url = (cfg.ollama_base_url or "").strip() or "http://localhost:11434"
        embed_model = DEFAULTS["ollama"]

        try:
            return OllamaEmbeddings(model=embed_model, base_url=base_url)
        except Exception as e:
            raise ValueError(
                f"Ollama embeddings failed. Make sure Ollama is running at {base_url} "
                f"and run: ollama pull {embed_model}. Details: {e}"
            )

    raise ValueError(f"Embeddings not configured for backend: {embedding_backend}")
