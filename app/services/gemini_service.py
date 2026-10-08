"""
Gemini API Service using Google Generative AI.
Cloud-based LLM for deployment (costs apply).

Configuration (server-side only - never expose to frontend/logs):
- GEMINI_API_KEY: required, read lazily on every call (never cached at import).
- GEMINI_MODEL: model name, defaults to a verified working model.

Timeout (application-level, SDK 0.3.x has no request timeout knob):
- generate_answer_async() runs the blocking SDK call in a worker thread
  with asyncio.wait_for. On timeout the request future is cancelled, but
  the parked thread is NOT killed (SDK limitation) - it stays blocked on
  its socket until the SDK/gRPC default expires. Bounded by design: at most
  MAX_TRANSIENT_RETRIES + 1 parked threads per question. Streaming has no
  per-request timeout for the same reason (see module note in stream_answer);
  client disconnect still terminates the HTTP stream on the next yield.

Retry policy (sync path only):
- Retried ONCE with backoff: DeadlineExceeded/504, ServiceUnavailable/503,
  and wait_for timeouts (genuinely transient).
- NEVER retried: 401/403 (auth), 404 (model), 429 (quota - retrying would
  multiply quota usage), config errors, empty responses.
- Streaming is never retried (a retried stream would duplicate tokens).

Error taxonomy (mapped to HTTP codes by query_routes):
- GeminiConfigError (missing key)          -> 503
- GeminiAuthError (401/403)                -> 503 (server credential problem)
- GeminiModelError (404 model not found)   -> 503 (server configuration)
- GeminiQuotaError (429)                   -> 503 (retry later)
- GeminiTimeoutError (deadline/504)        -> 504
- GeminiEmptyError (empty/blocked answer)  -> 502
- GeminiError (anything else)              -> 502
"""

import asyncio
import logging
import time
from typing import AsyncGenerator, Optional

import google.generativeai as genai
from google.api_core import exceptions as gapi_exceptions

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Application-level generation timeout (SDK 0.3.x exposes no timeout knob).
GENERATION_TIMEOUT_SECONDS = 120.0
# Retry budget for transient failures (sync path only, see module docstring).
MAX_TRANSIENT_RETRIES = 1
RETRY_BACKOFF_SECONDS = 2.0
_TRANSIENT_EXCEPTIONS = (
    gapi_exceptions.DeadlineExceeded,
    gapi_exceptions.ServiceUnavailable,
)


class GeminiError(Exception):
    """Base class for Gemini failures."""


class GeminiConfigError(GeminiError):
    """GEMINI_API_KEY missing."""


class GeminiAuthError(GeminiError):
    """API rejected our credentials (401/403) - server-side problem."""


class GeminiModelError(GeminiError):
    """Configured model not found (404) - server configuration problem."""


class GeminiQuotaError(GeminiError):
    """Quota/rate limit exhausted (429)."""


class GeminiTimeoutError(GeminiError):
    """Request timed out."""


class GeminiEmptyError(GeminiError):
    """API returned no usable text (empty or safety-blocked)."""


def _api_key() -> str:
    """Read the API key lazily (import-time reads go stale and break tests)."""
    import os

    key = os.getenv("GEMINI_API_KEY") or get_settings().gemini_api_key
    if not key:
        raise GeminiConfigError(
            "AI service is not configured (missing GEMINI_API_KEY). "
            "Set GEMINI_API_KEY in the server environment."
        )
    return key


def _model_name(explicit: Optional[str] = None) -> str:
    if explicit:
        return explicit
    return get_settings().gemini_model


def _configure() -> None:
    genai.configure(api_key=_api_key())


def check_gemini_connection() -> bool:
    """Config presence only - no network call (safe for health checks)."""
    import os

    return bool(os.getenv("GEMINI_API_KEY") or get_settings().gemini_api_key)


def build_grounded_prompt(context: str, question: str) -> str:
    """
    Build the grounded Q&A prompt shared by sync and streaming generation.

    Strictly separates DOCUMENT CONTEXT from QUESTION and forbids
    outside knowledge so the model refuses rather than hallucinates.
    """
    return f"""Answer the question using ONLY the document context below. Do not use any outside knowledge.

Rules:
- Answer ONLY from the supplied DOCUMENT CONTEXT.
- Do not invent facts, names, numbers, or dates.
- Preserve numbers, dates, and names from the context exactly.
- If the answer is not present in the context, reply exactly: "I couldn't find information about that in the uploaded document."
- Distinguish absence ("not in the document") from uncertainty (never guess).
- Keep the answer concise but useful.

DOCUMENT CONTEXT:
{context}

QUESTION:
{question}

ANSWER:"""


def _map_exception(exc: Exception) -> GeminiError:
    """Map SDK/transport errors to the taxonomy (no key/secret in messages)."""
    msg = str(exc)[:300]
    if isinstance(exc, (gapi_exceptions.Unauthenticated, gapi_exceptions.PermissionDenied)):
        return GeminiAuthError(f"AI service rejected server credentials: {msg}")
    if isinstance(exc, gapi_exceptions.NotFound):
        return GeminiModelError(
            f"Configured AI model is unavailable: {msg}. Check GEMINI_MODEL."
        )
    if isinstance(exc, gapi_exceptions.ResourceExhausted):
        return GeminiQuotaError(f"AI service quota exceeded, retry later: {msg}")
    if isinstance(exc, (gapi_exceptions.DeadlineExceeded, gapi_exceptions.ServiceUnavailable)):
        if isinstance(exc, gapi_exceptions.DeadlineExceeded):
            return GeminiTimeoutError(f"AI service timed out: {msg}")
        return GeminiError(f"AI service unavailable: {msg}")
    if "deadline" in type(exc).__name__.lower() or "timeout" in msg.lower():
        return GeminiTimeoutError(f"AI service timed out: {msg}")
    if "API key" in msg or "API_KEY" in msg or "401" in msg or "403" in msg:
        return GeminiAuthError("AI service rejected server credentials.")
    if "404" in msg or "not found" in msg.lower():
        return GeminiModelError("Configured AI model is unavailable. Check GEMINI_MODEL.")
    if "429" in msg or "quota" in msg.lower() or "rate" in msg.lower():
        return GeminiQuotaError("AI service quota exceeded, retry later.")
    return GeminiError(f"AI generation failed: {msg}")


def _extract_text(response) -> str:
    """Extract text or raise GeminiEmptyError (empty / safety-blocked)."""
    try:
        text = response.text
    except Exception as exc:
        feedback = getattr(response, "prompt_feedback", None)
        logger.warning("Gemini response blocked or unreadable (feedback=%s)", feedback)
        raise GeminiEmptyError(
            "AI service returned no usable answer (response blocked or empty)."
        ) from exc
    if not text or not text.strip():
        raise GeminiEmptyError("AI service returned an empty answer.")
    return text.strip()


def generate_answer_sync(
    context: str, question: str, model: Optional[str] = None
) -> str:
    """
    Generate a grounded answer using the Gemini API.

    Args:
        context: Retrieved document context (already relevance-filtered).
        question: User's question.
        model: Override model name (defaults to GEMINI_MODEL setting).

    Returns:
        Answer string (grounded in context, or explicit not-available).

    Raises:
        GeminiError subclasses - never leaks the API key.
    """
    name = _model_name(model)
    _configure()  # raises GeminiConfigError when key is missing
    prompt = build_grounded_prompt(context, question)

    try:
        started = time.time()
        logger.info("Generating answer (model=%s, context_chars=%s)", name, len(context))
        model_obj = genai.GenerativeModel(name)
        response = model_obj.generate_content(
            prompt,
            generation_config=genai.types.GenerationConfig(
                temperature=0.3,  # low: factual, grounded answers
                top_p=0.9,
                top_k=40,
                max_output_tokens=1024,
            ),
        )
        answer = _extract_text(response)
        logger.info("Answer generated (model=%s, time=%.1fs)", name, time.time() - started)
        return answer
    except GeminiError:
        raise
    except Exception as e:
        logger.error("Gemini generation failed (model=%s): %s", name, str(e)[:300])
        raise _map_exception(e) from e


async def generate_answer_async(
    context: str, question: str, model: Optional[str] = None,
    timeout: float = GENERATION_TIMEOUT_SECONDS,
) -> str:
    """
    Async wrapper with application-level timeout and transient retry.

    Runs the blocking SDK call in a worker thread (it is NOT async-safe
    to call directly from the event loop for long). Retries at most once,
    only for transient failures. See module docstring for the guarantees
    and the parked-thread caveat.
    """
    attempt = 0
    while True:
        attempt += 1
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(generate_answer_sync, context, question, model),
                timeout,
            )
        except TimeoutError as e:
            # wait_for expiry (generate_answer_sync only raises Gemini*).
            transient, mapped = True, GeminiTimeoutError(
                f"AI service timed out after {timeout:.0f}s (attempt {attempt})"
            )
        except Exception as e:
            transient = isinstance(e, _TRANSIENT_EXCEPTIONS)
            # generate_answer_sync usually raises already-mapped Gemini*
            # errors; raw SDK exceptions (e.g. from mocks) are mapped here
            # so callers only ever see the taxonomy.
            mapped = e if isinstance(e, GeminiError) else _map_exception(e)
        if transient and attempt <= MAX_TRANSIENT_RETRIES:
            logger.warning(
                "Transient Gemini failure (%s), retrying once after backoff",
                type(mapped).__name__,
            )
            await asyncio.sleep(RETRY_BACKOFF_SECONDS * attempt)
            continue
        raise mapped


async def stream_answer(
    context: str, question: str, model: Optional[str] = None
) -> AsyncGenerator[str, None]:
    """
    Stream answer tokens from the Gemini API (same prompt/config as sync).

    Yields:
        Token strings. Same error taxonomy as generate_answer_sync.
    """
    name = _model_name(model)
    _configure()  # raises GeminiConfigError when key is missing
    prompt = build_grounded_prompt(context, question)

    try:
        logger.info("Streaming answer (model=%s, context_chars=%s)", name, len(context))
        model_obj = genai.GenerativeModel(name)
        response = model_obj.generate_content(
            prompt,
            stream=True,
            generation_config=genai.types.GenerationConfig(
                temperature=0.3,
                top_p=0.9,
                top_k=40,
                max_output_tokens=1024,
            ),
        )
        yielded = False
        for chunk in response:
            if chunk.text:
                yielded = True
                yield chunk.text
        if not yielded:
            raise GeminiEmptyError("AI service returned an empty answer.")
        logger.info("Stream complete (model=%s)", name)
    except GeminiError:
        raise
    except Exception as e:
        logger.error("Gemini stream failed (model=%s): %s", name, str(e)[:300])
        raise _map_exception(e) from e
