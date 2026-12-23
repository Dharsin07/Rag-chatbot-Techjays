"""
Hugging Face Embeddings Provider

Provides local embedding generation using sentence-transformers.
Runs on CPU without requiring external API keys.
No rate limits, unlimited free usage.
"""

import logging
import os
from typing import Optional, Dict, Any
from pathlib import Path

logger = logging.getLogger(__name__)

# Default model - small, fast, good quality
DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

# Alternative models (all good quality, run locally)
AVAILABLE_MODELS = {
    "sentence-transformers/all-MiniLM-L6-v2": {
        "name": "MiniLM-L6 (384 dims)",
        "dims": 384,
        "speed": "⚡ Fast",
        "quality": "Good",
        "size": "22MB",
        "default": True,
    },
    "sentence-transformers/all-MiniLM-L12-v2": {
        "name": "MiniLM-L12 (384 dims)",
        "dims": 384,
        "speed": "Medium",
        "quality": "Better",
        "size": "33MB",
    },
    "sentence-transformers/all-mpnet-base-v2": {
        "name": "MPNet-Base (768 dims)",
        "dims": 768,
        "speed": "Medium",
        "quality": "Excellent",
        "size": "420MB",
    },
    "sentence-transformers/paraphrase-MiniLM-L6-v2": {
        "name": "Paraphrase-MiniLM (384 dims)",
        "dims": 384,
        "speed": "⚡ Fast",
        "quality": "Good",
        "size": "22MB",
    },
}

# Global cache for loaded models to avoid reloading
_MODEL_CACHE = {}


def get_available_hf_models() -> Dict[str, Dict[str, Any]]:
    """
    Get all available Hugging Face embedding models.
    
    Returns a dict of model_name -> {name, dims, speed, quality, size}
    """
    return AVAILABLE_MODELS.copy()


def get_model_dimensions(model_name: str) -> int:
    """
    Get the embedding dimension size for a model.
    
    Args:
        model_name: Model identifier
        
    Returns:
        Dimension size (e.g., 384, 768)
        
    Raises:
        ValueError: If model not found
    """
    if model_name not in AVAILABLE_MODELS:
        raise ValueError(
            f"Unknown model: {model_name}. "
            f"Available: {', '.join(AVAILABLE_MODELS.keys())}"
        )
    return AVAILABLE_MODELS[model_name]["dims"]


def get_hf_embeddings(model_name: str = DEFAULT_MODEL, use_cache: bool = True):
    """
    Get a Hugging Face embeddings instance.
    
    Models are cached globally to avoid reloading for every request.
    
    Args:
        model_name: Model identifier (from AVAILABLE_MODELS)
        use_cache: Whether to use cached model instances
        
    Returns:
        HuggingFaceEmbeddings instance
        
    Raises:
        ValueError: If model not found or langchain-huggingface not installed
    """
    if model_name not in AVAILABLE_MODELS:
        raise ValueError(
            f"Unknown model: {model_name}. "
            f"Available: {', '.join(AVAILABLE_MODELS.keys())}"
        )
    
    # Check cache
    if use_cache and model_name in _MODEL_CACHE:
        logger.debug(f"Using cached HF embeddings: {model_name}")
        return _MODEL_CACHE[model_name]
    
    try:
        from langchain_huggingface import HuggingFaceEmbeddings
        
        logger.info(f"Loading Hugging Face embeddings model: {model_name}")
        
        # Create embeddings instance with explicit CPU device
        embeddings = HuggingFaceEmbeddings(
            model_name=model_name,
            model_kwargs={"device": "cpu"},  # Force CPU usage
            encode_kwargs={"normalize_embeddings": True},
        )
        
        # Cache it
        if use_cache:
            _MODEL_CACHE[model_name] = embeddings
            logger.debug(f"Cached HF embeddings: {model_name}")
        
        return embeddings
        
    except ImportError:
        raise ValueError(
            "langchain-huggingface or sentence-transformers not installed. "
            "Run: pip install langchain-huggingface sentence-transformers"
        )
    except Exception as e:
        raise ValueError(
            f"Failed to load Hugging Face embeddings model {model_name}: {str(e)}"
        )


def test_hf_embeddings(model_name: str = DEFAULT_MODEL) -> Dict[str, Any]:
    """
    Test Hugging Face embeddings generation.
    
    Args:
        model_name: Model to test
        
    Returns:
        Dict with 'success' (bool), 'message' (str), and other info
    """
    try:
        embeddings = get_hf_embeddings(model_name, use_cache=False)
        
        # Test with a simple text
        test_text = "Hello, this is a test embedding."
        result = embeddings.embed_query(test_text)
        
        if result and len(result) > 0:
            dims = len(result)
            return {
                "success": True,
                "message": f"✓ Hugging Face embeddings working. Model: {model_name}",
                "model": model_name,
                "dimensions": dims,
                "sample_embedding_length": dims,
            }
        else:
            return {
                "success": False,
                "message": "Embeddings generated but empty",
            }
            
    except Exception as e:
        error_msg = str(e)
        return {
            "success": False,
            "message": f"Embeddings test failed: {error_msg[:150]}",
        }


def clear_model_cache():
    """
    Clear the global model cache.
    Call this if you want to free memory.
    """
    global _MODEL_CACHE
    _MODEL_CACHE.clear()
    logger.info("HF embeddings model cache cleared")


if __name__ == "__main__":
    # Test script
    print("Available Hugging Face Models:")
    for model_name, details in get_available_hf_models().items():
        marker = " [DEFAULT]" if details.get("default") else ""
        print(f"  {model_name}{marker}")
        print(f"    Dims: {details['dims']}, Speed: {details['speed']}, Quality: {details['quality']}, Size: {details['size']}")
