"""
Main FastAPI application entry point.
Initializes the application with CORS, middleware, and route handlers.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.core.config import get_settings
from app.core.database import init_db
from app.core.cache import get_redis_client, close_redis_client
from app.api import routes
from app.api import upload_routes
from app.api import query_routes
from app.api import admin_routes
from app.api import auth_routes
import logging
import asyncio

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def _lifespan(app: FastAPI):
    """
    Application lifespan (startup/shutdown). Replaces deprecated on_event
    handlers. Startup MUST NOT block - the port opens immediately and
    heavy init runs as fire-and-forget background tasks.
    """
    logger.info(f"DocuMind Backend started in {settings.env} mode")
    logger.info(f"API docs available at: http://{settings.host}:{settings.port}/docs")
    logger.info("Server is READY to accept requests")

    # Fire-and-forget background initialization tasks
    # These run asynchronously WITHOUT blocking the port
    asyncio.create_task(_async_init_db())
    asyncio.create_task(_async_init_redis())
    asyncio.create_task(_async_check_llm())

    yield

    # Shutdown: close Redis connection
    if settings.redis_enabled:
        try:
            logger.info("[SHUTDOWN] Closing Redis connection...")
            close_redis_client()
            logger.info("[SHUTDOWN] Redis connection closed")
        except Exception as e:
            logger.error(f"[SHUTDOWN] Error closing Redis: {str(e)}")

    logger.info("DocuMind Backend shutdown complete")


# Load settings (also fail-fast on placeholder production secrets - see config)
settings = get_settings()

# Initialize FastAPI application
app = FastAPI(
    title=settings.api_title,
    description=settings.api_description,
    version=settings.api_version,
    debug=settings.debug,
    lifespan=_lifespan,
)

# Configure CORS middleware
# Production frontend + localhost for development.
# Additional origins can be added via FRONTEND_URL (comma-separated).
PRODUCTION_FRONTEND_ORIGIN = "https://docu-mind-rag-based-document-q-a-en.vercel.app"

_cors_origins = [
    "http://localhost:3000",  # Next.js dev server
    "http://127.0.0.1:3000",
    PRODUCTION_FRONTEND_ORIGIN,
]

# FRONTEND_URL env var: single URL or comma-separated list of extra allowed origins
if settings.frontend_url:
    for _origin in settings.frontend_url.split(","):
        _origin = _origin.strip().rstrip("/")
        if _origin and _origin not in _cors_origins:
            _cors_origins.append(_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],  # Allow all HTTP methods
    allow_headers=["*"],  # Allow all headers
)

# Include API routes
app.include_router(routes.router)
app.include_router(auth_routes.router)  # Auth routes (login/register) - no auth required
app.include_router(upload_routes.router)
app.include_router(query_routes.router)
app.include_router(admin_routes.router)


# Health check endpoint (lightweight - no LLM generation calls)
@app.get("/health")
async def health_check():
    """
    Health check endpoint for deployment monitoring.

    Checks (without expensive LLM calls):
    - backend configuration (DATABASE_URL present, env)
    - database connectivity (SELECT 1 / create engine)
    - vector-store availability (ChromaDB path / collection count)
    - llm configuration presence only (GEMINI_API_KEY set, no network call)
    """
    import os
    from sqlalchemy import text

    db_status: str = "unreachable"
    db_error: str | None = None
    db_fallback = False
    try:
        from app.core.database import database_is_fallback, get_engine

        # With no DATABASE_URL the app uses a local SQLite fallback
        # (see app.core.database.resolve_database_url), so probe the
        # real engine instead of reporting not_configured.
        db_fallback = database_is_fallback()
        engine = get_engine()
        # Lightweight connectivity probe only
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception as e:
        db_status = "unreachable"
        db_error = f"{type(e).__name__}: {str(e)[:300]}"

    vector_status: str = "unknown"
    vector_error: str | None = None
    vector_count = None
    try:
        from app.services.vector_service import collection_stats

        stats = collection_stats()
        vector_count = stats.get("count")
        vector_status = "available"
    except Exception as e:
        vector_status = "unavailable"
        vector_error = f"{type(e).__name__}: {str(e)[:300]}"

    gemini_configured = bool(os.getenv("GEMINI_API_KEY") or settings.gemini_api_key)
    provider = (settings.llm_provider or "gemini").lower()
    # Answering requires an LLM: gemini needs its key, ollama needs nothing.
    # Without a usable provider the service cannot answer documents.
    llm_ready = gemini_configured if provider == "gemini" else True

    overall = (
        "healthy"
        if db_status == "connected" and vector_status == "available" and llm_ready
        else "degraded"
    )

    return {
        "status": overall,
        "version": settings.api_version,
        "environment": settings.env,
        "database": {
            "status": db_status,
            **(
                {"storage": "sqlite-fallback-ephemeral"}
                if db_fallback and db_status == "connected"
                else {}
            ),
            **({"error": db_error} if db_error else {}),
        },
        "vector_store": {
            "status": vector_status,
            **({"count": vector_count} if vector_count is not None else {}),
            **({"error": vector_error} if vector_error else {}),
        },
        "llm": {
            # Config presence only - no network/LLM call from health checks
            "configured": llm_ready,
            "mode": "cloud" if provider == "gemini" else "local",
            "service": "Gemini API" if provider == "gemini" else "Ollama",
        },
    }


async def _async_init_db():
    """Initialize database asynchronously in the background."""
    try:
        logger.info("[STARTUP] Initializing PostgreSQL database...")
        init_db()
        logger.info("✅ [STARTUP] PostgreSQL database initialized successfully")
    except Exception as e:
        logger.error(f"❌ [STARTUP] Failed to initialize database: {str(e)}", exc_info=True)


async def _async_init_redis():
    """Initialize Redis asynchronously in the background."""
    if settings.redis_enabled:
        try:
            logger.info("[STARTUP] Initializing Redis cache...")
            redis_client = get_redis_client()
            if redis_client:
                logger.info("✅ [STARTUP] Redis cache initialized successfully")
            else:
                logger.warning("⚠️  [STARTUP] Redis cache not available - caching disabled")
        except Exception as e:
            logger.warning(f"⚠️  [STARTUP] Redis initialization failed: {str(e)}")


async def _async_check_llm():
    """Check LLM health asynchronously in the background."""
    try:
        from app.services.llm_service import get_current_mode, check_connection
        mode = get_current_mode()
        is_healthy = check_connection()
        if mode == "ollama":
            logger.info("✅ [LLM] Using LOCAL Ollama (Phi-3) - Zero cost, unlimited queries")
        else:
            logger.info("✅ [LLM] Using CLOUD Gemini API - Production-ready, API key required")
        
        if not is_healthy:
            logger.warning(f"⚠️  [LLM] {mode.upper()} LLM service appears unreachable. Check configuration.")
    except Exception as e:
        logger.warning(f"⚠️  [LLM] Could not initialize LLM service: {str(e)}")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
