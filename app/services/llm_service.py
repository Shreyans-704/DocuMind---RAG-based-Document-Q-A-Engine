"""
LLM provider router for DocuMind.

- Production path: Gemini API ("gemini", the default via LLM_PROVIDER).
- Optional local path: Ollama ("ollama", local development only -
  never on Vercel/Render). Imported lazily so the Ollama health probe
  never runs unless the provider is selected.

Both providers expose identical signatures so Step 4 streaming can
reuse them without changes:
    generate_answer_sync(context, question, model=None) -> str
    stream_answer(context, question, model=None) -> async generator

Environment Variables:
- LLM_PROVIDER: "gemini" (default) or "ollama"
- GEMINI_API_KEY / GEMINI_MODEL: used by the gemini provider
"""

import logging
from typing import AsyncGenerator, Optional
import asyncio

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def get_current_mode() -> str:
    """Return the active provider name ('gemini' or 'ollama')."""
    return (get_settings().llm_provider or "gemini").lower()


def _gemini():
    from app.services import gemini_service

    return gemini_service


def _ollama():
    from app.services import local_llm_service  # lazy: module probes localhost on import

    return local_llm_service


def generate_answer_sync(
    context: str, question: str, model: Optional[str] = None
) -> str:
    """Generate an answer via the configured provider."""
    if get_current_mode() == "ollama":
        return _ollama().generate_answer_sync(context, question)
    return _gemini().generate_answer_sync(context, question, model=model)


async def generate_answer_async(
    context: str, question: str, model: Optional[str] = None
) -> str:
    """
    Async answer generation with timeout + transient retry (gemini path).

    The ollama path has no application timeout (local dev only).
    """
    if get_current_mode() == "ollama":
        return await asyncio.to_thread(
            _ollama().generate_answer_sync, context, question
        )
    return await _gemini().generate_answer_async(context, question, model=model)


async def stream_answer(
    context: str, question: str, model: Optional[str] = None
) -> AsyncGenerator[str, None]:
    """Stream an answer via the configured provider."""
    provider = _gemini() if get_current_mode() != "ollama" else _ollama()
    async for token in provider.stream_answer(context, question):
        yield token


def check_connection() -> bool:
    """Config presence check (no network/LLM call)."""
    if get_current_mode() == "ollama":
        return True  # local provider needs no key; live check happens per call
    return _gemini().check_gemini_connection()


async def health_check() -> dict:
    """Provider health for diagnostics (no expensive calls)."""
    mode = get_current_mode()
    healthy = check_connection()
    return {
        "healthy": healthy,
        "mode": "cloud" if mode == "gemini" else "local",
        "service": "Gemini API" if mode == "gemini" else "Ollama",
    }
