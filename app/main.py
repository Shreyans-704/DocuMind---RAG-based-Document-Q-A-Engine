"""
Main FastAPI application entry point.
Initializes the application with CORS, middleware, and route handlers.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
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

# Load settings
settings = get_settings()

# Initialize FastAPI application
app = FastAPI(
    title=settings.api_title,
    description=settings.api_description,
    version=settings.api_version,
    debug=settings.debug,
)

# Configure CORS middleware
# Policy: Allow requests from frontend (localhost:3000) and future production domains
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",  # Next.js dev server
        "http://localhost:8000",  # FastAPI dev server
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8000",
    ],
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


# 🚀 Hybrid LLM Health Check Endpoint
@app.get("/health")
async def health_check():
    """
    Health check endpoint that includes LLM configuration.
    Useful for deployment monitoring and debugging.
    """
    from app.services.llm_service import get_current_mode, check_connection
    
    is_healthy = check_connection()
    
    return {
        "status": "healthy",
        "version": settings.api_version,
        "environment": settings.env,
        "llm": {
            "healthy": is_healthy,
            "mode": get_current_mode(),
            "service": "Gemini API",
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
        if mode == "local":
            logger.info("✅ [LLM] Using LOCAL Ollama (Phi-3) - Zero cost, unlimited queries")
        else:
            logger.info("✅ [LLM] Using CLOUD Gemini API - Production-ready, API key required")
        
        if not is_healthy:
            logger.warning(f"⚠️  [LLM] {mode.upper()} LLM service appears unreachable. Check configuration.")
    except Exception as e:
        logger.warning(f"⚠️  [LLM] Could not initialize LLM service: {str(e)}")


@app.on_event("startup")
async def startup_event():
    """
    Application startup event handler.
    Runs once when the application starts.
    This event MUST NOT block - port must open immediately!
    """
    logger.info(f"🚀 DocuMind Backend started in {settings.env} mode")
    logger.info(f"📍 API docs available at: http://{settings.host}:{settings.port}/docs")
    logger.info("⚡ Server is READY to accept requests")
    
    # Fire-and-forget background initialization tasks
    # These run asynchronously WITHOUT blocking the port
    asyncio.create_task(_async_init_db())
    asyncio.create_task(_async_init_redis())
    asyncio.create_task(_async_check_llm())


@app.on_event("shutdown")
async def shutdown_event():
    """
    Application shutdown event handler.
    Runs once when the application shuts down.
    """
    # Phase 10: Close Redis connection
    if settings.redis_enabled:
        try:
            logger.info("[SHUTDOWN] Closing Redis connection...")
            close_redis_client()
            logger.info("✅ [SHUTDOWN] Redis connection closed")
        except Exception as e:
            logger.error(f"❌ [SHUTDOWN] Error closing Redis: {str(e)}")
    
    print("🛑 DocuMind Backend shutdown complete")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
