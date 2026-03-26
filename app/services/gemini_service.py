"""
Gemini API Service using Google Generative AI
Cloud-based LLM for deployment (costs apply)
"""

import logging
import os
from typing import AsyncGenerator
import google.generativeai as genai

logger = logging.getLogger(__name__)

# Get Gemini API Key from environment
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
MODEL_NAME = "gemini-1.5-flash"  # Fast, cost-effective model

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
else:
    logger.warning("⚠️ GEMINI_API_KEY not set. Gemini service will not work.")


def check_gemini_connection() -> bool:
    """Check if Gemini API is accessible."""
    try:
        if not GEMINI_API_KEY:
            logger.error("❌ GEMINI_API_KEY is not configured")
            return False
        return True
    except Exception as e:
        logger.error(f"❌ Gemini connection check failed: {str(e)}")
        return False


def generate_answer_sync(context: str, question: str, model: str = MODEL_NAME) -> str:
    """
    Generate an answer using Gemini API.
    
    Args:
        context: Retrieved document context (chunks)
        question: User's question
        model: Model name to use (default: gemini-1.5-flash)
        
    Returns:
        Generated answer string
        
    Raises:
        Exception: If Gemini API is not configured or generation fails
    """
    if not check_gemini_connection():
        raise RuntimeError(
            "❌ Gemini API is not configured. Please set GEMINI_API_KEY environment variable."
        )
    
    prompt = f"""Based on the following document context, answer the user's question concisely.

If the answer is not in the context, say "I don't have that information in the provided document."

Context:
{context}

Question: {question}

Answer:"""
    
    try:
        logger.info(f"[GEMINI] Generating answer using {model}...")
        
        model_obj = genai.GenerativeModel(model)
        response = model_obj.generate_content(
            prompt,
            generation_config=genai.types.GenerationConfig(
                temperature=0.7,
                top_p=0.9,
                top_k=40,
                max_output_tokens=1024,
            ),
        )
        
        if not response.text:
            raise Exception("Empty response from Gemini API")
        
        answer = response.text.strip()
        logger.info(f"[GEMINI] ✅ Answer generated successfully")
        return answer
        
    except Exception as e:
        logger.error(f"[GEMINI] Generation error: {str(e)}", exc_info=True)
        raise


async def stream_answer(
    context: str, question: str, model: str = MODEL_NAME
) -> AsyncGenerator[str, None]:
    """
    Stream answer tokens from Gemini API.
    
    Args:
        context: Retrieved document context
        question: User's question
        model: Model name to use
        
    Yields:
        Token strings as they are generated
        
    Raises:
        RuntimeError: If Gemini API is not configured
    """
    if not check_gemini_connection():
        raise RuntimeError(
            "❌ Gemini API is not configured. Please set GEMINI_API_KEY environment variable."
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
        logger.info(f"[GEMINI] Streaming answer using {model}...")
        
        model_obj = genai.GenerativeModel(model)
        
        response = model_obj.generate_content(
            prompt,
            stream=True,
            generation_config=genai.types.GenerationConfig(
                temperature=0.7,
                top_p=0.9,
                top_k=40,
                max_output_tokens=1024,
            ),
        )
        
        for chunk in response:
            if chunk.text:
                yield chunk.text
        
        logger.info(f"[GEMINI] ✅ Stream complete")
        
    except Exception as e:
        logger.error(f"[GEMINI] Stream error: {str(e)}", exc_info=True)
        raise
