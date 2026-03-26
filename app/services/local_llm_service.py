"""
Local LLM Service using Ollama (Llama 2/3)
Zero cost, unlimited queries, runs locally.
"""

import logging
import requests
import json
from typing import AsyncGenerator, Optional

logger = logging.getLogger(__name__)

# Ollama configuration
OLLAMA_API_URL = "http://localhost:11434/api"
MODEL_NAME = "phi3"  # Using Phi 3 (faster, lighter than Llama 2)
TIMEOUT = 300  # 5 minutes timeout for generation


def check_ollama_connection() -> bool:
    """Check if Ollama is running and accessible."""
    try:
        response = requests.get(f"{OLLAMA_API_URL}/tags", timeout=5)
        return response.status_code == 200
    except Exception as e:
        logger.error(f"❌ Ollama connection failed: {str(e)}")
        return False


def pull_model_if_needed(model: str = MODEL_NAME) -> bool:
    """Pull model from Ollama if not already available."""
    try:
        logger.info(f"Checking if {model} is available...")
        response = requests.get(f"{OLLAMA_API_URL}/tags", timeout=10)
        
        if response.status_code == 200:
            models = response.json().get("models", [])
            model_names = [m.get("name", "").split(":")[0] for m in models]
            
            if model in model_names or f"{model}:latest" in [m.get("name") for m in models]:
                logger.info(f"✅ {model} is already available")
                return True
        
        logger.info(f"Pulling {model}... This may take a few minutes...")
        response = requests.post(
            f"{OLLAMA_API_URL}/pull",
            json={"name": model},
            timeout=3600,  # 1 hour timeout for pulling
        )
        
        return response.status_code == 200
    except Exception as e:
        logger.error(f"Failed to pull model: {str(e)}")
        return False


def generate_answer_sync(context: str, question: str, model: str = MODEL_NAME) -> str:
    """
    Generate an answer using local Ollama + Llama model.
    
    Args:
        context: Retrieved document context (chunks)
        question: User's question
        model: Model name to use (default: llama2)
        
    Returns:
        Generated answer string
        
    Raises:
        Exception: If Ollama is not running or generation fails
    """
    if not check_ollama_connection():
        raise RuntimeError(
            "❌ Ollama is not running. Please start Ollama:\n"
            "1. Download from https://ollama.ai\n"
            "2. Run: ollama serve\n"
            "3. In another terminal: ollama pull llama2"
        )
    
    prompt = f"""Based on the following document context, answer the user's question concisely.

If the answer is not in the context, say "I don't have that information in the provided document."

Context:
{context}

Question: {question}

Answer:"""
    
    try:
        logger.info(f"[LOCAL_LLM] Generating answer using {model}...")
        
        response = requests.post(
            f"{OLLAMA_API_URL}/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
            },
            timeout=TIMEOUT,
        )
        
        if response.status_code != 200:
            raise Exception(f"Ollama API error: {response.status_code}")
        
        result = response.json()
        answer = result.get("response", "").strip()
        
        logger.info(f"[LOCAL_LLM] ✅ Answer generated successfully")
        return answer
        
    except requests.exceptions.Timeout:
        raise RuntimeError(
            "⏱️ Request timed out. The model is taking too long to respond. "
            "Try a simpler question or reduce context size."
        )
    except Exception as e:
        logger.error(f"[LOCAL_LLM] Generation error: {str(e)}", exc_info=True)
        raise


async def stream_answer(
    context: str, question: str, model: str = MODEL_NAME
) -> AsyncGenerator[str, None]:
    """
    Stream answer tokens from local Ollama model.
    Uses non-streaming API for stability - Phi-3 needs careful handling.
    
    Args:
        context: Retrieved document context
        question: User's question
        model: Model name to use
        
    Yields:
        Token strings as they are generated
        
    Raises:
        RuntimeError: If Ollama is not running
    """
    if not check_ollama_connection():
        raise RuntimeError(
            "❌ Ollama is not running. Please start Ollama on localhost:11434"
        )
    
    prompt = f"""You are a helpful assistant answering questions based on provided document context.

IMPORTANT RULES:
- Answer ONLY using the provided context
- Be concise and clear
- No repetition
- If information is not in context, say "This information is not in the provided document"

CONTEXT:
{context}

QUESTION:
{question}

ANSWER:"""
    
    try:
        logger.info(f"[LOCAL_LLM] Streaming answer using {model}...")
        
        # Use non-streaming mode for stability with Phi-3
        response = requests.post(
            f"{OLLAMA_API_URL}/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
            },
            timeout=TIMEOUT,
        )
        
        if response.status_code != 200:
            logger.error(f"[LOCAL_LLM] Ollama error: {response.status_code}")
            raise Exception(f"Ollama API error: {response.status_code}")
        
        data = response.json()
        full_response = data.get("response", "").strip()
        
        # Clean output to remove duplication
        cleaned = _remove_duplication(full_response)
        
        # Yield the entire response at once (still works with async generator)
        if cleaned:
            yield cleaned
        
        logger.info(f"[LOCAL_LLM] ✅ Stream complete")
        
    except Exception as e:
        logger.error(f"[LOCAL_LLM] Stream error: {str(e)}", exc_info=True)
        raise


def _remove_duplication(text: str) -> str:
    """Remove word-level duplication that Phi-3 sometimes produces."""
    import re
    # Remove repeated words/phrases
    text = re.sub(r'\b(\w+)(\s+\1)+\b', r'\1', text, flags=re.IGNORECASE)
    return text.strip()


# Initialize and verify Ollama on startup
logger.info("[LOCAL_LLM] Checking Ollama connection...")
if check_ollama_connection():
    logger.info("✅ Ollama is running and ready (Phi 3 model)")
else:
    logger.warning("⚠️ Ollama is not running yet. It will be initialized when needed.")
