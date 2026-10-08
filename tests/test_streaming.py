"""
Step 4 streaming tests. Gemini streaming is always mocked; the relevance
gate uses the real local embedding + Chroma stack on isolated docs.
"""
import asyncio
import json
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import gemini_service, streaming_service
from app.services.rag_service import NO_CONTEXT_ANSWER


def run(coro):
    return asyncio.run(coro)


async def collect(gen):
    return [json.loads(line) async for line in gen]


def _s8_doc_id():
    reportlab = pytest.importorskip("reportlab")
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import letter
    from app.services.rag_service import ingest_document, generate_doc_id

    async def setup():
        tmp = os.path.join(os.path.dirname(__file__), "s8stream.pdf")
        c = canvas.Canvas(tmp, pagesize=letter)
        y = 750
        for ln in ["The company was founded in 2018.",
                   "The headquarters are in Bangalore.",
                   "The product has 3 pricing plans."]:
            c.drawString(72, y, ln)
            y -= 20
        c.showPage()
        c.save()
        return await ingest_document(tmp, generate_doc_id(), filename="s8stream.pdf")

    return run(setup())["doc_id"]


async def _mock_stream(tokens):
    for t in tokens:
        yield t


def test_relevant_streams_tokens_and_done():
    doc_id = _s8_doc_id()
    with patch("app.services.streaming_service.stream_answer",
               return_value=_mock_stream(["2018", " it is."])):
        events = run(collect(streaming_service.stream_query_response(
            "When was the company founded?", doc_id)))
    types = [e["type"] for e in events]
    assert types[0] == "step"
    assert "metadata" in types and types[-1] == "done"
    tokens = "".join(e.get("content", "") for e in events if e["type"] == "token")
    assert "2018" in tokens
    meta = next(e for e in events if e["type"] == "metadata")
    assert meta["status"] == "ready" and meta["chunks"] >= 1
    src = meta["sources"][0]
    assert src["filename"] == "s8stream.pdf" and "page" in src and "score" in src


def test_irrelevant_never_calls_gemini_stream():
    doc_id = _s8_doc_id()
    called = False

    async def spy(*a, **k):
        nonlocal called
        called = True
        yield "should not happen"

    with patch("app.services.streaming_service.stream_answer", side_effect=spy):
        events = run(collect(streaming_service.stream_query_response(
            "What is the capital of France?", doc_id)))
    assert called is False
    types = [e["type"] for e in events]
    assert types[-1] == "done" and "token" in types
    tokens = "".join(e.get("content", "") for e in events if e["type"] == "token")
    assert tokens == NO_CONTEXT_ANSWER
    meta = next(e for e in events if e["type"] == "metadata")
    assert meta["status"] == "no_context" and meta["sources"] == []


def _error_events(exc):
    async def boom(*a, **k):
        raise exc
        yield "x"  # pragma: no cover
    chunks = [{"rank": 1, "content": "c", "document_id": "d", "chunk_index": 0,
               "page": 1, "filename": "f.pdf", "similarity_score": 0.9}]
    with patch("app.services.streaming_service.retrieve_relevant",
               return_value={"question": "q", "retrieved": chunks,
                             "passing": chunks, "scores": [0.9],
                             "min_similarity": 0.35}), \
         patch("app.services.streaming_service.stream_answer", side_effect=boom):
        return run(collect(streaming_service.stream_query_response("q?", "d")))


def test_stream_timeout_error_event():
    events = _error_events(gemini_service.GeminiTimeoutError("timed out"))
    assert events[-1]["type"] == "done"
    err = next(e for e in events if e["type"] == "error")
    assert "timed out" in err["content"]


def test_stream_quota_error_event():
    events = _error_events(gemini_service.GeminiQuotaError("quota exceeded"))
    err = next(e for e in events if e["type"] == "error")
    assert "quota" in err["content"] and events[-1]["type"] == "done"


def test_stream_missing_key_error_event():
    events = _error_events(gemini_service.GeminiConfigError("no key"))
    err = next(e for e in events if e["type"] == "error")
    assert "not configured" in err["content"] and events[-1]["type"] == "done"


def test_stream_empty_error_event():
    events = _error_events(gemini_service.GeminiEmptyError("empty"))
    err = next(e for e in events if e["type"] == "error")
    assert events[-1]["type"] == "done" and err["content"]


def test_stream_vector_failure_event():
    with patch("app.services.streaming_service.retrieve_relevant",
               side_effect=RuntimeError("Vector store unavailable")):
        events = run(collect(streaming_service.stream_query_response("q?", "d")))
    err = next(e for e in events if e["type"] == "error")
    assert "Vector store" in err["content"] and events[-1]["type"] == "done"


def test_stream_invalid_question_event():
    events = run(collect(streaming_service.stream_query_response("   ", "d")))
    assert events[-1]["type"] == "done"
    assert next(e for e in events if e["type"] == "error")


def test_sse_framing_parseable():
    doc_id = _s8_doc_id()
    with patch("app.services.streaming_service.stream_answer",
               return_value=_mock_stream(["hi"])):
        async def drain():
            return [line async for line in
                    streaming_service.stream_with_sse_format("When founded?", doc_id)]
        raw = run(drain())
    assert raw and all(l.startswith("data: ") for l in raw)
    payloads = [json.loads(l[6:]) for l in raw]
    assert payloads[-1]["type"] == "done"


def test_metadata_uses_filtered_context():
    doc_id = _s8_doc_id()
    out = run(streaming_service.stream_metadata_context(
        "What is the capital of France?", doc_id))
    assert out["status"] == "no_content" and out["chunks_count"] == 0
    out2 = run(streaming_service.stream_metadata_context(
        "When was the company founded?", doc_id))
    assert out2["status"] == "ready" and out2["chunks_count"] >= 1
    assert out2["sources"][0]["filename"] == "s8stream.pdf"


def test_token_estimate_no_tiktoken_needed():
    doc_id = _s8_doc_id()
    out = run(streaming_service.estimate_tokens_in_context(
        "When was the company founded?", doc_id))
    assert out["status"] == "success" and out["input_tokens"] > 0


# ---------- route-level HTTP mapping ----------

def _client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app, raise_server_exceptions=False)


def test_ask_maps_quota_to_503_not_500():
    from unittest.mock import AsyncMock
    with patch("app.api.query_routes.answer_question",
               new=AsyncMock(side_effect=gemini_service.GeminiQuotaError("quota"))):
        r = _client().post("/api/query/ask",
                           json={"question": "q?", "top_k": 3})
    assert r.status_code == 503, r.text[:200]


def test_ask_maps_timeout_to_504_not_500():
    from unittest.mock import AsyncMock
    with patch("app.api.query_routes.answer_question",
               new=AsyncMock(side_effect=gemini_service.GeminiTimeoutError("t"))):
        r = _client().post("/api/query/ask",
                           json={"question": "q?", "top_k": 3})
    assert r.status_code == 504, r.text[:200]


def test_ask_maps_config_to_503_not_500():
    from unittest.mock import AsyncMock
    with patch("app.api.query_routes.answer_question",
               new=AsyncMock(side_effect=gemini_service.GeminiConfigError("k"))):
        r = _client().post("/api/query/ask",
                           json={"question": "q?", "top_k": 3})
    assert r.status_code == 503, r.text[:200]
    assert "GEMINI_API_KEY" not in r.text


def test_context_only_gate_no_misleading_sources():
    doc_id = _s8_doc_id()
    r = _client().post("/api/query/context-only",
                       json={"question": "What is the capital of France?",
                             "doc_id": doc_id, "top_k": 3})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "no_context" and body["retrieved_chunks"] == []
