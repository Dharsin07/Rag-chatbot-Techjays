"""
Groq LLM Provider Integration

Provides access to Groq's API for LLM responses.
Supports multiple chat models with streaming and conversation history.
"""

import os
import logging
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)

# Groq available chat models (verified as of latest API - December 2026)
# These are the fastest and most reliable models available on Groq
GROQ_MODELS = {
    "openai/gpt-oss-120b": {
        "name": "OpenAI GPT-OSS 120B",
        "context": 128000,
        "speed": "⚡ Very Fast",
    },
    "openai/gpt-oss-20b": {
        "name": "OpenAI GPT-OSS 20B (Lightweight)",
        "context": 128000,
        "speed": "⚡ Extremely Fast",
    },
}

DEFAULT_MODEL = "openai/gpt-oss-120b"


def get_available_groq_models() -> Dict[str, Dict[str, Any]]:
    """
    Get all available Groq models.
    
    Returns a dict of model_id -> {name, context, speed}
    """
    return GROQ_MODELS.copy()


def validate_groq_model(model_id: str) -> bool:
    """
    Validate if a model ID is available on Groq.
    
    Args:
        model_id: The model ID to validate
        
    Returns:
        True if model is available, False otherwise
    """
    return model_id in GROQ_MODELS


def get_groq_llm(api_key: str, model: str, temperature: float = 0.2, streaming: bool = True):
    """
    Create a Groq ChatGroq LLM instance.
    
    Args:
        api_key: Groq API key
        model: Model ID (should be validated with validate_groq_model first)
        temperature: Temperature for generation (0.0-2.0)
        streaming: Whether to use streaming
        
    Returns:
        ChatGroq instance
        
    Raises:
        ValueError: If API key is missing or model is invalid
    """
    if not api_key:
        raise ValueError("Groq API key is missing. Add it in Settings.")
    
    if not validate_groq_model(model):
        available = ", ".join(GROQ_MODELS.keys())
        raise ValueError(
            f"Invalid Groq model: {model}. "
            f"Available models: {available}"
        )
    
    try:
        from langchain_groq import ChatGroq
        
        llm = ChatGroq(
            model=model,
            temperature=temperature,
            api_key=api_key,
            streaming=streaming,
        )
        
        return llm
        
    except ImportError:
        raise ValueError(
            "langchain-groq not installed. Run: "
            "pip install langchain-groq"
        )
    except Exception as e:
        raise ValueError(f"Failed to initialize Groq LLM: {str(e)}")


def test_groq_connection(api_key: str, model: str = DEFAULT_MODEL) -> Dict[str, Any]:
    """
    Test Groq API connection and model availability.
    
    Args:
        api_key: Groq API key
        model: Model to test
        
    Returns:
        Dict with 'success' (bool) and 'message' (str)
    """
    try:
        if not api_key:
            return {"success": False, "message": "API key is required"}
        
        if not validate_groq_model(model):
            return {
                "success": False, 
                "message": f"Model {model} not available. Available: {', '.join(GROQ_MODELS.keys())}"
            }
        
        from langchain_groq import ChatGroq
        
        llm = ChatGroq(
            model=model,
            api_key=api_key,
            temperature=0.0,
        )
        
        # Try a simple invocation
        response = llm.invoke("Say 'OK' if you can read this.")
        
        if response and response.content:
            return {
                "success": True,
                "message": f"✓ Groq API connection successful. Model: {model}",
                "model": model,
            }
        else:
            return {
                "success": False,
                "message": "API responded but with empty content",
            }
            
    except Exception as e:
        error_msg = str(e)
        if "401" in error_msg or "Unauthorized" in error_msg:
            return {
                "success": False,
                "message": "Invalid API key. Check your Groq API key in Settings.",
            }
        elif "rate" in error_msg.lower():
            return {
                "success": False,
                "message": "Rate limit exceeded. Wait a moment and try again.",
            }
        elif "model" in error_msg.lower():
            return {
                "success": False,
                "message": f"Model not available: {model}",
            }
        else:
            return {
                "success": False,
                "message": f"Connection error: {error_msg[:100]}",
            }


if __name__ == "__main__":
    # Test script
    print("Available Groq Models:")
    for model_id, details in get_available_groq_models().items():
        print(f"  {model_id}: {details['name']} (Context: {details['context']}, {details['speed']})")
