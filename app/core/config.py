"""
Application configuration management.
Loads settings from environment variables using Pydantic v1.
"""

import logging
import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

logger = logging.getLogger(__name__)
try:
    # Pydantic v1 (as pinned in requirements.txt)
    from pydantic import BaseSettings
except ImportError:  # Pydantic v2+: BaseSettings moved to pydantic-settings
    from pydantic_settings import BaseSettings
from functools import lru_cache
from typing import Optional

# Load environment variables
ROOT_DIR = Path(__file__).parent.parent.parent
ENV_FILE = ROOT_DIR / ".env"

if ENV_FILE.exists():
    load_dotenv(ENV_FILE)
else:
    load_dotenv()


class Settings(BaseSettings):
    # Environment
    env: str = "development"
    debug: bool = True
    log_level: str = "INFO"

    # FastAPI Configuration
    host: str = "0.0.0.0"
    port: int = 8000  # Overridden by $PORT on Render (see render.yaml startCommand)
    api_version: str = "v1"
    api_title: str = "DocuMind"
    api_description: str = "RAG-based Document Q&A Engine"

    # CORS / Frontend
    # Comma-separated extra origins, e.g. "https://my-preview.vercel.app"
    # Primary production frontend is also hardcoded as a safe default in app/main.py.
    frontend_url: Optional[str] = None

    # Database Configuration
    # Local dev: sqlite:///./documind.db | Production (Render): postgresql://... (injected)
    database_url: Optional[str] = None

    # Redis Configuration
    redis_url: Optional[str] = None
    redis_cache_ttl_seconds: int = 86400
    redis_embedding_ttl_seconds: int = 604800
    redis_enabled: bool = True

    # Vector DB
    chroma_db_path: str = "./data/chroma_db"

    # Supabase (optional / currently unused by services)
    supabase_url: Optional[str] = None
    supabase_key: Optional[str] = None

    # LLM
    gemini_api_key: Optional[str] = None
    # Stable working default verified against the API (2026-10): gemini-1.5-flash
    # and gemini-2.x return 404 for this SDK/key. Override per environment.
    gemini_model: str = "gemini-3.8-flash"
    # Answer-generation provider: "gemini" (production) or "ollama" (optional local dev).
    llm_provider: str = "gemini"

    # RAG relevance gate (cosine similarity, higher = more similar).
    # Calibrated on the deterministic 3-fact doc (MiniLM-L6-V2, dim 384):
    #   relevant Q top-1:   founded 0.588, headquarters 0.670, pricing 0.388
    #   irrelevant Q top-1: revenue 0.435, CEO 0.409, France-capital 0.164
    # 0.35 retains all relevant while rejecting clearly out-of-domain queries
    # (France/quantum ~0.06-0.16) without a Gemini call. In-domain-but-absent
    # queries (revenue/CEO) can still cross on short docs and are stopped by
    # the grounded prompt's "not available" rule instead. Override per env.
    rag_min_similarity: float = 0.35

    # JWT
    jwt_secret_key: str = "your-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expiration_hours: int = 24
    jwt_refresh_expiration_days: int = 7

    class Config:
        env_file = str(ENV_FILE)
        case_sensitive = False
        extra = "allow"


def _on_render() -> bool:
    """True when running on Render (it injects these env vars)."""
    return bool(
        os.getenv("RENDER")
        or os.getenv("RENDER_EXTERNAL_URL")
        or os.getenv("RENDER_SERVICE_ID")
    )


@lru_cache()
def get_settings() -> Settings:
    settings = Settings()

    if _on_render():
        # A manually-created Render service may have no ENV/DEBUG set at
        # all. That used to boot this app in development mode with
        # debug=True, leaking full tracebacks to browsers. On Render it
        # is production by definition, so never run debug there.
        if "ENV" not in os.environ:
            settings.env = "production"
        settings.debug = False

    # Fail fast on placeholder secrets in production (public defaults would
    # allow forged JWTs). Development keeps convenient defaults.
    if settings.env == "production" and settings.jwt_secret_key in {
        "your-secret-key-change-in-production",
        "change-me-in-production-use-openssl-rand-hex-32",
        "your-super-secret-key-change-in-production",
    }:
        if _on_render():
            # Do not crash the deployed demo, and do not keep a public
            # forgeable secret either: use a random per-process secret.
            # Tokens stop working on restart until a real JWT_SECRET_KEY
            # is set in the Render dashboard.
            settings.jwt_secret_key = secrets.token_hex(32)
            logger.warning(
                "JWT_SECRET_KEY is not set on Render; using a random "
                "per-process secret. Set JWT_SECRET_KEY in the Render "
                "dashboard for stable logins."
            )
        else:
            raise RuntimeError(
                "JWT_SECRET_KEY uses a placeholder value in production. "
                "Set a real JWT_SECRET_KEY secret (e.g. openssl rand -hex 32)."
            )
    return settings