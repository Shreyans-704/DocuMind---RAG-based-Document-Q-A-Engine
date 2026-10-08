"""
Streaming service for DocuMind.

Shares the exact RAG stages with the synchronous /ask path:

    retrieve_relevant  (retrieval + RAG_MIN_SIMILARITY gate)
    build_context      (Page/Source metadata, bounded, no secrets)
    build_sources      (filename/page/score citation metadata)
    stream_answer      (same GEMINI_MODEL/key/timeout/prompt/errors)

Protocol (newline-delimited JSON, preserved for the frontend parser):
    {"type": "step", "content": "..."}
    {"type": "metadata", "sources": [...], "chunks": N, "status": "ready"|"no_context"}
    {"type": "token", "content": "..."}
    {"type": "error", "content": "..."}
    {"type": "done"}

No-context streams emit metadata + refusal token + done WITHOUT calling
Gemini. Every path terminates with done (or an error event + done) so the
browser never waits indefinitely. HTTP status codes cannot change
mid-stream, so the Step-3 taxonomy is expressed as in-band error events.
"""

import json
import logging
from typing import AsyncGenerator, Dict, List, Optional

from app.services.llm_service import stream_answer
from app.services import gemini_service
from app.services.rag_service import (
    NO_CONTEXT_ANSWER,
    build_context,
    build_sources,
    retrieve_relevant,
)

logger = logging.getLogger(__name__)


def _event(payload: Dict) -> str:
    """Encode one NDJSON event line (frontend splits on newlines)."""
    return json.dumps(payload) + "\n"


def _stream_error_content(exc: BaseException) -> str:
    """Map failures to safe in-band error messages (no secrets/traces)."""
    if isinstance(exc, ValueError):
        return str(exc)[:300]
    if isinstance(exc, gemini_service.GeminiConfigError):
        return "AI answer service is not configured on the server."
    if isinstance(
        exc,
        (
            gemini_service.GeminiAuthError,
            gemini_service.GeminiModelError,
            gemini_service.GeminiQuotaError,
        ),
    ):
        return str(exc)[:300]
    if isinstance(exc, gemini_service.GeminiTimeoutError):
        return "AI answer service timed out, please retry."
    if isinstance(exc, gemini_service.GeminiError):
        return str(exc)[:300]
    if isinstance(exc, RuntimeError):
        return str(exc)[:300]  # vector store failures surface here
    return "Streaming failed. Please retry."


def _metadata_event(passing: List[Dict], status: str) -> str:
    return _event(
        {
            "type": "metadata",
            "sources": build_sources(passing),
            "chunks": len(passing),
            "status": status,
        }
    )


async def stream_query_response(
    question: str,
    doc_id: Optional[str] = None,
    top_k: int = 5,
) -> AsyncGenerator[str, None]:
    """
    Stream a grounded answer token-by-token.

    Event order (success): step → metadata(ready) → step → token* → done.
    Event order (no context): step → metadata(no_context) → token(refusal) → done.
    Errors: error → done. Gemini is never called without passing context.

    Yields:
        NDJSON event lines (one JSON object per line).
    """
    try:
        if not question or not isinstance(question, str) or not question.strip():
            raise ValueError("Question must be a non-empty string")
        if top_k < 1 or top_k > 5:
            raise ValueError("top_k must be between 1 and 5")

        logger.info("[STREAM] question=%.100s doc_id=%s top_k=%s", question, doc_id, top_k)
        yield _event({"type": "step", "content": "Retrieving document chunks..."})

        gated = await retrieve_relevant(question, doc_id, top_k)
        passing = gated["passing"]
        logger.info("[STREAM] retrieved=%s passing=%s", len(gated["retrieved"]), len(passing))

        if not passing:
            logger.info("[STREAM] No chunk passed the relevance gate - no Gemini call")
            yield _metadata_event([], "no_context")
            yield _event({"type": "token", "content": NO_CONTEXT_ANSWER})
            yield _event({"type": "done"})
            return

        yield _metadata_event(passing, "ready")
        yield _event({"type": "step", "content": "Generating response..."})

        context = build_context(passing)
        try:
            async for token in stream_answer(context, gated["question"]):
                yield _event({"type": "token", "content": token})
        except Exception as e:
            logger.error("[STREAM] Generation error: %s", str(e)[:200])
            yield _event({"type": "error", "content": _stream_error_content(e)})
            yield _event({"type": "done"})
            return

        yield _event({"type": "done"})
        logger.info("[STREAM] Stream complete")

    except Exception as e:
        logger.error("[STREAM] Fatal error: %s", str(e)[:200])
        yield _event({"type": "error", "content": _stream_error_content(e)})
        yield _event({"type": "done"})


async def stream_with_sse_format(
    question: str,
    doc_id: Optional[str] = None,
    top_k: int = 5,
) -> AsyncGenerator[str, None]:
    """
    Same event sequence as stream_query_response, wrapped in SSE framing
    (`data: {...}` followed by a blank line) for EventSource consumers.
    """
    logger.info("[SSE] Starting SSE stream")
    try:
        async for line in stream_query_response(
            question=question,
            doc_id=doc_id,
            top_k=top_k,
        ):
            event_data = json.loads(line.strip())
            yield f"data: {json.dumps(event_data)}\n\n"
    except Exception as e:
        logger.error("[SSE] Streaming error: %s", str(e)[:200])
        yield f"data: {json.dumps({'type': 'error', 'content': _stream_error_content(e)})}\n\n"


async def stream_metadata_context(
    question: str,
    doc_id: Optional[str] = None,
    top_k: int = 5,
) -> Dict:
    """
    Describe the FILTERED context that answering would use (no Gemini call).

    Returns chunks_count/sources/top_confidence/total_context_chars plus
    status ("ready" | "no_content" | "error"). Sources keep legacy keys
    (rank/confidence/preview) with filename/page/score added.
    """
    try:
        logger.info("[METADATA] Gathering filtered context metadata")
        gated = await retrieve_relevant(question, doc_id, top_k)
        passing = gated["passing"]

        if not passing:
            return {
                "chunks_count": 0,
                "sources": [],
                "top_confidence": "N/A",
                "total_context_chars": 0,
                "retrieved_count": len(gated["retrieved"]),
                "status": "no_content",
            }

        context_text = build_context(passing)
        summaries = [
            {
                "rank": s["rank"],
                "confidence": f"{(s['score'] or 0):.0%}",
                "preview": s["preview"],
                "filename": s["filename"],
                "page": s["page"],
                "score": s["score"],
            }
            for s in build_sources(passing)
        ]
        return {
            "chunks_count": len(passing),
            "sources": summaries,
            "top_confidence": f"{(passing[0].get('similarity_score') or 0):.0%}",
            "total_context_chars": len(context_text),
            "retrieved_count": len(gated["retrieved"]),
            "status": "ready",
        }
    except Exception as e:
        logger.error("[METADATA] Error gathering metadata: %s", str(e)[:200])
        return {
            "chunks_count": 0,
            "sources": [],
            "top_confidence": "N/A",
            "total_context_chars": 0,
            "status": "error",
            "error": _stream_error_content(e),
        }


async def estimate_tokens_in_context(
    question: str,
    doc_id: Optional[str] = None,
    top_k: int = 5,
) -> Dict:
    """
    Estimate token usage for the FILTERED context (no Gemini call, no
    tiktoken dependency - uses a ~4 chars/token heuristic).

    cost is reported as 0.0 with an explicit note: server-side pricing is
    not configured. Response shape is unchanged for existing consumers.
    """
    try:
        metadata = await stream_metadata_context(question, doc_id, top_k)
        if metadata["status"] == "error":
            return {"status": "error", "error": metadata.get("error", "Unknown error")}

        context_tokens = (len(question) + metadata["total_context_chars"]) // 4
        estimated_output = 400
        return {
            "input_tokens": context_tokens,
            "estimated_output_tokens": estimated_output,
            "total_estimated": context_tokens + estimated_output,
            "estimated_cost_usd": 0.0,
            "cost_note": "Server-side pricing is not configured; tokens are heuristic (~4 chars/token).",
            "status": "success",
        }
    except Exception as e:
        logger.error("[TOKENS] Error estimating tokens: %s", str(e)[:200])
        return {"status": "error", "error": _stream_error_content(e)}
