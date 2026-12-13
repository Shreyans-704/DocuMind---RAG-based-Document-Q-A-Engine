"""
Step 5 production-readiness regression tests.

Covers: cross-document isolation, strict-auth 401 (no 500), malformed
credentials, CORS origins, upload validation, health degraded states,
and the production JWT placeholder guard. No API key or server needed
(Gemini paths use the mocked patterns from earlier suites where needed).
"""
import asyncio
import io
import os
import sys
from unittest.mock import AsyncMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def run(coro):
    return asyncio.run(coro)


def _client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app, raise_server_exceptions=False)


def _pdf_bytes(lines):
    reportlab = pytest.importorskip("reportlab")
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import letter
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    c = canvas.Canvas(path, pagesize=letter)
    y = 750
    for ln in lines:
        c.drawString(72, y, ln[:100])
        y -= 20
    c.showPage()
    c.save()
    with open(path, "rb") as f:
        data = f.read()
    os.remove(path)
    return data


# ---------- ANN-miss fallback (exact doc slice, no index) ----------

def test_ann_miss_falls_back_to_exact_match():
    from app.services import vector_service
    chunks = [{"rank": 1, "content": "The company headquarters are in Bangalore.",
               "document_id": "d", "chunk_index": 0, "page": 1,
               "filename": "f.pdf", "similarity_score": 0.6}]
    empty_ann = {"ids": [[]], "distances": [[]], "documents": [[]], "metadatas": [[]]}

    class FakeCol:
        def query(self, **kwargs):
            return empty_ann

        def get(self, **kwargs):
            return {"ids": ["d_chunk_0"],
                    "documents": [chunks[0]["content"]],
                    "metadatas": [{"document_id": "d", "chunk_index": 0,
                                   "page": 1, "filename": "f.pdf"}],
                    "embeddings": [[0.1] * 384]}

    with patch.object(vector_service, "_collection", return_value=FakeCol()):
        out = vector_service.retrieve_chunks([0.1] * 384, doc_id="d", top_k=3)
    assert len(out["results"]) == 1
    assert "Bangalore" in out["results"][0]["content"]
    assert out["results"][0]["document_id"] == "d"


def test_ann_miss_empty_doc_stays_empty():
    from app.services import vector_service

    class FakeCol:
        def query(self, **kwargs):
            return {"ids": [[]], "distances": [[]], "documents": [[]], "metadatas": [[]]}

        def get(self, **kwargs):
            return {"ids": [], "documents": [], "metadatas": [], "embeddings": []}

    with patch.object(vector_service, "_collection", return_value=FakeCol()):
        out = vector_service.retrieve_chunks([0.1] * 384, doc_id="ghost", top_k=3)
    assert out == {"results": []}


# ---------- document isolation (Bangalore vs Delhi) ----------

def test_cross_document_isolation():
    from app.services.rag_service import ingest_document, generate_doc_id
    from app.services.embedding_service import create_query_embedding
    from app.services.vector_service import retrieve_chunks, delete_doc_chunks

    async def setup():
        tmp_a = os.path.join(os.path.dirname(__file__), "iso_a.pdf")
        tmp_b = os.path.join(os.path.dirname(__file__), "iso_b.pdf")
        for path, lines in [
            (tmp_a, ["The company headquarters are in Bangalore.", " relevant context alpha"]),
            (tmp_b, ["The company headquarters are in Delhi.", " relevant context beta"]),
        ]:
            reportlab = pytest.importorskip("reportlab")
            from reportlab.pdfgen import canvas
            from reportlab.lib.pagesizes import letter
            c = canvas.Canvas(path, pagesize=letter)
            y = 750
            for ln in lines:
                c.drawString(72, y, ln)
                y -= 20
            c.showPage()
            c.save()
        try:
            doc_a = await ingest_document(tmp_a, generate_doc_id(), filename="iso_a.pdf")
            doc_b = await ingest_document(tmp_b, generate_doc_id(), filename="iso_b.pdf")
            return doc_a["doc_id"], doc_b["doc_id"]
        finally:
            for p in (tmp_a, tmp_b):
                if os.path.exists(p):
                    os.remove(p)

    doc_a, doc_b = run(setup())
    try:
        qe = create_query_embedding("Where are the headquarters?")
        ra = retrieve_chunks(qe, doc_id=doc_a, top_k=3)
        rb = retrieve_chunks(qe, doc_id=doc_b, top_k=3)
        assert any("Bangalore" in r["content"] for r in ra["results"]), ra
        assert all("Delhi" not in r["content"] for r in ra["results"])
        assert any("Delhi" in r["content"] for r in rb["results"]), rb
        assert all("Bangalore" not in r["content"] for r in rb["results"])
    finally:
        delete_doc_chunks(doc_a)
        delete_doc_chunks(doc_b)


# ---------- auth ----------

def _form_login(client, username, password):
    return client.post(
        "/api/auth/login",
        data={"username": username, "password": password},
    )


def test_form_login_email_and_username():
    import uuid
    c = _client()
    suffix = uuid.uuid4().hex[:8]
    uname, email = f"login_u_{suffix}", f"login_u_{suffix}@x.com"
    assert c.post("/api/auth/register", json={
        "username": uname, "email": email,
        "password": "Password123!"}).status_code in (200, 201)
    r = _form_login(c, email, "Password123!")
    assert r.status_code == 200 and r.json().get("access_token"), r.text[:200]
    r = _form_login(c, uname, "Password123!")
    assert r.status_code == 200 and r.json().get("access_token"), r.text[:200]
    r = _form_login(c, uname, "WrongPass1!")
    assert r.status_code == 401, r.text[:200]


def test_strict_auth_anonymous_is_401_not_500():
    r = _client().post("/api/query/stream-sse",
                       json={"question": "hi", "top_k": 3})
    assert r.status_code == 401, r.text[:200]


def test_strict_auth_malformed_token_no_crash():
    r = _client().post(
        "/api/query/stream-sse", json={"question": "hi", "top_k": 3},
        headers={"Authorization": "Bearer this-is-not-a-valid-token"})
    assert r.status_code in (401, 403), r.text[:200]


def test_optional_auth_malformed_token_ok():
    # /ask uses optional auth: bad token degrades to anonymous, no crash.
    with patch("app.api.query_routes.answer_question",
               new=AsyncMock(return_value={"answer": "a", "context_used": 0,
                                           "sources": [], "status": "success"})):
        r = _client().post(
            "/api/query/ask", json={"question": "hi", "top_k": 3},
            headers={"Authorization": "Bearer garbage-token"})
    assert r.status_code == 200, r.text[:200]


# ---------- CORS ----------

def test_cors_production_allowed_localhost_allowed_evil_rejected():
    c = _client()
    prod = c.options(
        "/health",
        headers={"Origin": "https://docu-mind-rag-based-document-q-a-en.vercel.app",
                 "Access-Control-Request-Method": "GET"})
    assert prod.headers.get("access-control-allow-origin") == \
        "https://docu-mind-rag-based-document-q-a-en.vercel.app"
    local = c.options(
        "/health",
        headers={"Origin": "http://localhost:3000",
                 "Access-Control-Request-Method": "GET"})
    assert local.headers.get("access-control-allow-origin") == "http://localhost:3000"
    evil = c.get("/health", headers={"Origin": "https://evil.example.com"})
    assert evil.headers.get("access-control-allow-origin") is None


# ---------- upload validation ----------

def test_upload_rejects_non_pdf_empty_and_missing():
    c = _client()
    r = c.post("/api/documents/upload",
               files={"file": ("note.txt", b"hello", "text/plain")})
    assert r.status_code == 400, r.text[:200]
    r = c.post("/api/documents/upload",
               files={"file": ("empty.pdf", b"", "application/pdf")})
    assert r.status_code == 400, r.text[:200]


def test_validate_file_authoritative_limit():
    from app.api.upload_routes import validate_file, MAX_FILE_SIZE
    ok, _, code = validate_file("a.pdf", 100)
    assert ok and code == 200
    ok, _, code = validate_file("a.pdf", MAX_FILE_SIZE + 1)
    assert not ok and code == 413
    ok, _, code = validate_file("a.txt", 100)
    assert not ok and code == 400


# ---------- health ----------

def test_health_reports_connected_services():
    body = _client().get("/health").json()
    assert body["database"]["status"] == "connected"
    assert body["vector_store"]["status"] == "available"
    assert body["status"] in ("healthy", "degraded")


def test_health_sqlite_fallback_without_database_url():
    # No DATABASE_URL (the deployed Render service had none) must not
    # 500 uploads: the app falls back to a local SQLite file and
    # health reports it honestly as ephemeral fallback storage.
    import app.main as main
    saved = main.settings.database_url
    main.settings.database_url = None
    try:
        body = _client().get("/health").json()
        assert body["database"]["status"] == "connected"
        assert body["database"]["storage"] == "sqlite-fallback-ephemeral"
    finally:
        main.settings.database_url = saved


def test_health_degraded_without_llm_key(monkeypatch):
    import app.main as main
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(main.settings, "gemini_api_key", None)
    monkeypatch.setattr(main.settings, "llm_provider", "gemini")
    body = _client().get("/health").json()
    assert body["llm"]["configured"] is False
    assert body["status"] == "degraded"


def test_production_placeholder_jwt_rejected(monkeypatch):
    import app.core.config as cfg
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", "your-secret-key-change-in-production")
    cfg.get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError):
            cfg.get_settings()
    finally:
        cfg.get_settings.cache_clear()
