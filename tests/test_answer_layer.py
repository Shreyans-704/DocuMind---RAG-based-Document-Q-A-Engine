"""
Step 3 answer-layer tests. No API key, no server, no network required.

- Gemini is always mocked (generate_answer in rag_service namespace).
- Retrieval uses the real local embedding + Chroma stack on isolated
  collections (deterministic, no network after first model download).
"""
import asyncio
import os
import sys
from unittest.mock import AsyncMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import gemini_service, rag_service


# ---------- prompt / context unit tests ----------

def test_prompt_separates_question_and_context():
    ctx = "[Source 1 | Page 1 | f.pdf]\nThe company was founded in 2018."
    prompt = gemini_service.build_grounded_prompt(ctx, "When founded?")
    assert "DOCUMENT CONTEXT:" in prompt
    assert "QUESTION:" in prompt
    assert "When founded?" in prompt
    assert "ONLY" in prompt
    assert "I couldn't find information about that in the uploaded document." in prompt


def test_context_excludes_internals():
    chunks = [{
        "rank": 1, "content": "The company was founded in 2018.",
        "document_id": "doc-1", "chunk_index": 0,
        "page": 2, "filename": "f.pdf", "similarity_score": 0.7,
    }]
    ctx = rag_service.build_context(chunks)
    assert "Page 2" in ctx and "f.pdf" in ctx and "2018" in ctx
    assert "embedding" not in ctx.lower()
    assert "GEMINI_API_KEY" not in ctx


def test_filter_by_relevance():
    chunks = [{"similarity_score": 0.6}, {"similarity_score": 0.35}, {"similarity_score": 0.1}]
    kept = rag_service.filter_by_relevance(chunks, 0.35)
    assert len(kept) == 2


# ---------- gate tests with mocked retrieval + mocked Gemini ----------

def _chunk(sim, content="content"):
    return {"rank": 1, "chunk_id": "d_chunk_0", "similarity_score": sim,
            "document_id": "d", "chunk_index": 0, "page": 1,
            "filename": "f.pdf", "content": content}


def run(coro):
    return asyncio.run(coro)


def test_relevant_calls_gemini():
    with patch("app.services.rag_service.retrieve_chunks",
               return_value={"results": [_chunk(0.7, "founded 2018")]}), \
         patch("app.services.rag_service.generate_answer",
               new=AsyncMock(return_value="2018")) as gen:
        out = run(rag_service.answer_question("When founded?", "d"))
    assert out["status"] == "success" and out["gemini_called"] is True
    assert out["answer"] == "2018" and out["context_used"] == 1
    gen.assert_called_once()
    src = out["sources"][0]
    assert src["filename"] == "f.pdf" and src["page"] == 1 and src["score"] == 0.7


def test_irrelevant_does_not_call_gemini():
    with patch("app.services.rag_service.retrieve_chunks",
               return_value={"results": [_chunk(0.1, "unrelated")]}), \
         patch("app.services.rag_service.generate_answer",
               new=AsyncMock()) as gen:
        out = run(rag_service.answer_question("Capital of France?", "d"))
    gen.assert_not_called()
    assert out["status"] == "no_context" and out["gemini_called"] is False
    assert out["answer"] == rag_service.NO_CONTEXT_ANSWER
    assert out["sources"] == [] and out["context_used"] == 0


def test_empty_question_rejected():
    with pytest.raises(ValueError):
        run(rag_service.answer_question("   ", "d"))


def test_gemini_config_error_propagates():
    with patch("app.services.rag_service.retrieve_chunks",
               return_value={"results": [_chunk(0.9)]}), \
         patch("app.services.rag_service.generate_answer",
               new=AsyncMock(side_effect=gemini_service.GeminiConfigError("no key"))):
        with pytest.raises(gemini_service.GeminiConfigError):
            run(rag_service.answer_question("q?", "d"))


def test_gemini_empty_error_propagates():
    with patch("app.services.rag_service.retrieve_chunks",
               return_value={"results": [_chunk(0.9)]}), \
         patch("app.services.rag_service.generate_answer",
               new=AsyncMock(side_effect=gemini_service.GeminiEmptyError("empty"))):
        with pytest.raises(gemini_service.GeminiEmptyError):
            run(rag_service.answer_question("q?", "d"))


# ---------- timeout / retry (sync path only, mocked SDK) ----------

def test_transient_deadline_retried_once():
    from google.api_core import exceptions as gex
    calls = []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise gex.DeadlineExceeded("504 slow")
        return "recovered"

    with patch("app.services.gemini_service.generate_answer_sync", side_effect=flaky):
        out = run(gemini_service.generate_answer_async("ctx", "q?", timeout=30))
    assert out == "recovered" and len(calls) == 2


def test_model_not_found_never_retried():
    from google.api_core import exceptions as gex
    calls = []

    def missing(*a, **k):
        calls.append(1)
        raise gex.NotFound("404 no such model")

    with patch("app.services.gemini_service.generate_answer_sync", side_effect=missing):
        with pytest.raises(gemini_service.GeminiModelError):
            run(gemini_service.generate_answer_async("ctx", "q?", timeout=30))
    assert len(calls) == 1


def test_quota_never_retried():
    from google.api_core import exceptions as gex
    calls = []

    def limited(*a, **k):
        calls.append(1)
        raise gex.ResourceExhausted("429 quota")

    with patch("app.services.gemini_service.generate_answer_sync", side_effect=limited):
        with pytest.raises(gemini_service.GeminiQuotaError):
            run(gemini_service.generate_answer_async("ctx", "q?", timeout=30))
    assert len(calls) == 1


def test_wait_timeout_maps_to_504_error():
    # A builtin TimeoutError surfacing through the worker is treated as a
    # timeout (indistinguishable from wait_for expiry) and mapped accordingly.
    with patch("app.services.gemini_service.generate_answer_sync",
               side_effect=lambda *a, **k: (_ for _ in ()).throw(TimeoutError("x"))):
        with pytest.raises(gemini_service.GeminiTimeoutError):
            run(gemini_service.generate_answer_async("ctx", "q?", timeout=30))
    # True wait_for expiry path: slow sync function exceeds the timeout.
    import time as _t

    def slow(*a, **k):
        _t.sleep(30)
        return "late"

    with patch("app.services.gemini_service.generate_answer_sync", side_effect=slow):
        with pytest.raises(gemini_service.GeminiTimeoutError):
            run(gemini_service.generate_answer_async("ctx", "q?", timeout=0.2))

def test_map_exceptions():
    from google.api_core import exceptions as gex
    assert isinstance(gemini_service._map_exception(gex.NotFound("404")), gemini_service.GeminiModelError)
    assert isinstance(gemini_service._map_exception(gex.Unauthenticated("401")), gemini_service.GeminiAuthError)
    assert isinstance(gemini_service._map_exception(gex.PermissionDenied("403")), gemini_service.GeminiAuthError)
    assert isinstance(gemini_service._map_exception(gex.ResourceExhausted("429")), gemini_service.GeminiQuotaError)
    assert isinstance(gemini_service._map_exception(gex.DeadlineExceeded("504")), gemini_service.GeminiTimeoutError)
    assert isinstance(gemini_service._map_exception(RuntimeError("boom")), gemini_service.GeminiError)


def test_missing_key_is_config_error(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    # NOTE: gemini_service bound get_settings at import - patch it there.
    monkeypatch.setattr("app.services.gemini_service.get_settings",
                        lambda: type("S", (), {"gemini_api_key": None,
                                              "gemini_model": "m"})())
    with pytest.raises(gemini_service.GeminiConfigError):
        gemini_service._api_key()
    with pytest.raises(gemini_service.GeminiConfigError):
        gemini_service.generate_answer_sync("ctx", "q?")


# ---------- Section-8 shaped test: real retrieval, mocked Gemini ----------

def _s8_doc_id():
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import letter
    tmp = os.path.join(os.path.dirname(__file__), "s8.pdf")
    c = canvas.Canvas(tmp, pagesize=letter)
    y = 750
    for ln in ["The company was founded in 2018.",
               "The headquarters are in Bangalore.",
               "The product has 3 pricing plans."]:
        c.drawString(72, y, ln)
        y -= 20
    c.showPage()
    c.save()
    return tmp


def test_section8_gate_behavior():
    """Q1-Q3 cross the gate (Gemini called); Q6 does not."""
    reportlab = pytest.importorskip("reportlab", reason="PDF builder needed for e2e-shaped test")
    from app.services.rag_service import ingest_document, generate_doc_id

    async def setup():
        return await ingest_document(_s8_doc_id(), generate_doc_id(), filename="s8.pdf")

    res = run(setup())
    doc_id = res["doc_id"]
    assert res["chunks_count"] > 0

    async def ask(q):
        with patch("app.services.rag_service.generate_answer",
                   new=AsyncMock(return_value="MOCKED")) as gen:
            out = await rag_service.answer_question(q, doc_id)
            return out, gen.call_count

    for q in ["When was the company founded?",
              "Where is the company headquartered?",
              "How many pricing plans does the product have?"]:
        out, calls = run(ask(q))
        assert calls == 1 and out["gemini_called"] is True, q

    out, calls = run(ask("What is the capital of France?"))
    assert calls == 0 and out["gemini_called"] is False
    assert out["answer"] == rag_service.NO_CONTEXT_ANSWER
