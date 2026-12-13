# 🧠 DocuMind – AI-Powered Document Q&A Engine

DocuMind is a full-stack AI application that allows users to upload PDF documents and ask questions about them in natural language.
It uses a **Retrieval-Augmented Generation (RAG)** pipeline combined with a **local LLM (Ollama + Phi-3)** to provide accurate, context-based answers — without relying on paid APIs.

---

## 🚀 Features

* 📄 Upload and process PDF documents
* 💬 Ask questions in natural language
* 🧠 Context-aware answers using RAG
* ⚡ Fully local AI (no API cost, no quota limits)
* 🔍 Semantic search using vector embeddings
* 🧩 Clean UI with real-time responses

---
## Preview :- 
<img width="1919" height="877" alt="image" src="https://github.com/user-attachments/assets/bbb7ba7f-63ac-43ff-8798-4970f9a88a4a" />
<img width="1919" height="888" alt="image" src="https://github.com/user-attachments/assets/72305b57-ca82-4aaf-b279-3b920b579911" />
<img width="1531" height="867" alt="Screenshot 2026-03-27 000045" src="https://github.com/user-attachments/assets/f601ad06-d2c8-4b2e-afec-99a2d85ea718" />

---
## 🏗️ Tech Stack

### 🔹 Backend

* Python
* FastAPI
* LangChain
* FAISS (Vector Database)
* Ollama (Phi-3 local LLM)

### 🔹 Frontend

* HTML / CSS / JavaScript (or React if used)

---

## 🧠 How It Works

1. User uploads a PDF
2. Document is split into chunks
3. Chunks are converted into embeddings
4. Stored in vector database (FAISS)
5. User asks a question
6. Relevant chunks are retrieved
7. Local LLM (Phi-3 via Ollama) generates answer based on context

---

## ⚙️ Installation & Setup

### 🔹 1. Clone the repository

```bash
git clone https://github.com/Shreyans-704/DocuMind---RAG-based-Document-Q-A-Engine.git
cd DocuMind---RAG-based-Document-Q-A-Engine
```

---

### 🔹 2. Setup Backend

```bash
# 1. Backend
python -m venv venv && venv\Scripts\activate        # Windows
pip install -r requirements.txt
cp .env.example .env                                 # then edit values
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 2. Frontend (new terminal)
cd DocuMind-Frontend
npm install
echo NEXT_PUBLIC_API_URL=http://localhost:8000 > .env.local
npm run dev                                          # http://localhost:3000
```

Local Postgres/Redis without installing them (optional):

```bash
docker compose up postgres redis
# DATABASE_URL=postgresql://documind:documind_password@localhost:5432/documind
# REDIS_URL=redis://localhost:6379
```

Without Postgres, SQLite works out of the box: `DATABASE_URL=sqlite:///./documind.db`.

## Environment variables

Backend (see `.env.example` for the full template):

| Variable | Required | Default | Notes |
|---|---|---|---|
| `ENV` | no | `development` | `production` on Render |
| `HOST` / `PORT` | no | `0.0.0.0` / `8000` | Render injects `$PORT`; never set it manually there |
| `DATABASE_URL` | no | SQLite fallback | Render: injected from PostgreSQL (`fromDatabase`) for durable storage. If unset, the app falls back to a local SQLite file (`/tmp/documind.db` on Render, ephemeral) so upload + Q&A still work. Supports `postgres://` scheme |
| `FRONTEND_URL` | prod | — | Extra CORS origins (comma-separated); production Vercel URL is built in |
| `JWT_SECRET_KEY` | prod | placeholder (dev only) | **Production refuses to boot with a placeholder** — set via `openssl rand -hex 32` |
| `GEMINI_API_KEY` | **yes** | — | Server-side secret only. Never `NEXT_PUBLIC_*`, never logged, never in responses |
| `GEMINI_MODEL` | no | `gemini-3.8-flash` | Verified working with `google-generativeai==0.3.1`; older `gemini-1.5-flash`/`2.x` return 404 |
| `LLM_PROVIDER` | no | `gemini` | `ollama` = optional local dev only (never on Render/Vercel) |
| `RAG_MIN_SIMILARITY` | no | `0.35` | Cosine-similarity relevance gate (see below) |
| `REDIS_URL` / `REDIS_ENABLED` | no | localhost / `True` | Optional cache; app runs fine with Redis down (`REDIS_ENABLED=False` on Render free) |
| `CHROMA_DB_PATH` | no | `./data/chroma_db` | Ephemeral on Render free tier (see limitations) |

Frontend (`DocuMind-Frontend/.env.local`):

| Variable | Required | Notes |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | **yes in production** | Backend URL. Missing in production = loud build/runtime error (no silent localhost fallback). Local dev falls back to `http://localhost:8000` with a console warning |

## API endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | no | DB connectivity, vector-store availability, LLM config presence (no LLM call). `healthy` only if DB + vectors + provider all OK, else `degraded` |
| `POST` | `/api/documents/upload` | optional | PDF upload → extract → chunk → embed → Chroma → `ready` (or persisted `error`). 400 non-PDF/empty/corrupt, 413 oversize (>25 MB) |
| `GET` | `/api/documents/` | optional | Own documents (`ready`/`processing`/`error`) |
| `GET`/`DELETE` | `/api/documents/{id}` | optional | Fetch / delete (delete also removes vectors) |
| `POST` | `/api/query/ask` | optional | Grounded sync answer + `sources[]` (`rank, document_id, filename, page, similarity/score, preview`) |
| `POST` | `/api/query/stream` | optional | NDJSON token stream (see below) |
| `POST` | `/api/query/context-only` | no | Filtered retrieval only (no LLM): chunks, `no_context` when gated out |
| `POST` | `/api/query/stream-metadata` | **required** | Filtered-context metadata (no LLM call) |
| `POST` | `/api/query/stream-token-estimate` | **required** | Heuristic token estimate (no LLM call) |
| `POST` | `/api/query/stream-sse` | **required** | Same events as `/stream` in SSE framing |
| `POST` | `/api/auth/register`, `/api/auth/login` | no | JWT auth (optional for Q&A; required for SSE/metadata/token endpoints) |

Error taxonomy: invalid → 400/422, unauthenticated → 401, no-context → 200 + refusal, AI config/quota/model/auth/vector → 503, AI timeout → 504, generation failure → 502. Streams express these as in-band `error` events + `done`.

## Streaming protocol (`/stream`, NDJSON — one JSON object per line)

```
{"type":"step","content":"Retrieving document chunks..."}
{"type":"metadata","sources":[{"rank":1,"filename":"f.pdf","page":2,"score":0.71,"preview":"..."}],"chunks":1,"status":"ready"}
{"type":"step","content":"Generating response..."}
{"type":"token","content":"The company..."}
{"type":"done"}
```

No-context: `step → metadata(status=no_context, sources=[]) → token(refusal) → done` (no Gemini connection opened). Errors: `error → done`. The `metadata` event is additive — older clients ignore it safely.

## Relevance threshold

`RAG_MIN_SIMILARITY` (default `0.35`, cosine similarity) was calibrated on a deterministic 3-fact document: relevant queries scored 0.388–0.670, clearly-unrelated ones 0.06–0.16. In-domain-but-absent queries (e.g. revenue/CEO on short docs) can still cross the gate and are stopped by the grounded prompt's exact-refusal rule instead. Tune per corpus via the env var.

## Render deployment (backend)

`render.yaml` provisions `documind-backend` (Python) + `documind-db` (Postgres free):

- `startCommand: uvicorn app.main:app --host 0.0.0.0 --port $PORT` (Render injects `$PORT`)
- `healthCheckPath: /health`
- `DATABASE_URL` via `fromDatabase` (no hardcoded credentials)
- Secrets (`GEMINI_API_KEY`, `JWT_SECRET_KEY`, `REDIS_URL`) via `sync: false` dashboard values
- `ENV=production`, `DEBUG=False`, `LLM_PROVIDER=gemini`, `GEMINI_MODEL`, `RAG_MIN_SIMILARITY=0.35`, `REDIS_ENABLED=False`

## Vercel deployment (frontend)

Set `NEXT_PUBLIC_API_URL` to the Render backend URL in the Vercel project settings (required at build time — `NEXT_PUBLIC_*` values are inlined). CORS already allows the production Vercel origin plus localhost dev origins.

## Security notes

- Secrets live only in server env / Render dashboard; the frontend contains none.
- Production refuses placeholder `JWT_SECRET_KEY`; auth endpoints return 401 (never 500) for missing/malformed credentials; document access is user-scoped, and vector queries are `doc_id`-filtered (UUIDs are unguessable capability IDs).
- Error responses never include keys, paths, or stack traces.

## Known limitations (honest)

1. **Chroma persistence**: local disk persists across restarts; **Render free/ephemeral disk loses vectors on redeploy/restart**. Re-upload after redeploys, or migrate to a managed vector DB later.
2. **Gemini timeouts**: SDK 0.3.x exposes no request-timeout knob. Sync answers have an app-level timeout (120 s) + one transient retry (504/503 only — never 401/403/404/429); streaming has no per-request timeout (client disconnect ends the HTTP stream). Upstream 504/429 flakiness is mapped to 504/503, not hidden.
3. **No relevance silver bullet**: in-domain-but-absent questions rely on the grounded prompt refusal (verified working).
4. **Docker Compose is local-infra only** (Postgres/Redis); there is no supported containerized backend deployment — use Render.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Uploads reset after a redeploy | `DATABASE_URL` is unset, so the ephemeral SQLite fallback is in use (`/health` shows `sqlite-fallback-ephemeral`). Set it from Render PostgreSQL for durable storage |
| `AI service is not configured` (503) | `GEMINI_API_KEY` missing server-side |
| `Configured AI model is unavailable` (503) | Model retired — update `GEMINI_MODEL` (list via API) |
| `AI service timed out` (504) / quota (503) | Upstream flakiness — retry; check quota |
| `I couldn't find information...` | Gate filtered everything (check `applied_threshold` via `/context-only`) or absent in doc |
| Frontend `NEXT_PUBLIC_API_URL is not configured` | Set it in Vercel env (rebuild) or `.env.local` locally |
| Boot `RuntimeError: JWT_SECRET_KEY uses a placeholder` | Production guard — set a real secret |

## Tests

```bash
pip install pytest reportlab httpx   # test-only tools (not in requirements.txt)
python -m pytest tests/ -q
```

Covers: answer gating + refusal, streaming events/order, SSE framing, metadata/token gates, exception→HTTP mapping, cross-document isolation (Bangalore/Delhi), auth 401s, CORS origins, upload validation, health states, JWT guard, Gemini timeout/retry policy.
