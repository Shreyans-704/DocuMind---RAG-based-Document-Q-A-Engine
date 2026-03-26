"""
Application configuration management.
Loads settings from environment variables using Pydantic v2.
"""

import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings
from functools import lru_cache

# Load environment variables from .env file
# Find the root directory (where .env is located)
ROOT_DIR = Path(__file__).parent.parent.parent
ENV_FILE = ROOT_DIR / ".env"

if ENV_FILE.exists():
    load_dotenv(ENV_FILE)
else:
    # Try current directory
    load_dotenv()


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.
    Supports different environments: development, staging, production.
    """

    # Environment
    env: str = "development"
    debug: bool = True
    log_level: str = "INFO"

    # FastAPI Configuration
    host: str = "0.0.0.0"
    port: int = 8000
    api_version: str = "v1"
    api_title: str = "DocuMind"
    api_description: str = "RAG-based Document Q&A Engine"

    # Database Configuration (Phase 8)
    database_url: str | None = None

    # Redis Configuration (Phase 10: Caching)
    redis_url: str | None = None
    redis_cache_ttl_seconds: int = 86400  # 24 hours for query responses
    redis_embedding_ttl_seconds: int = 604800  # 7 days for embeddings
    redis_enabled: bool = True

    # Vector Database Configuration (Phase 4)
    chroma_db_path: str = "./data/chroma_db"

    # Supabase Configuration (Phase 4)
    supabase_url: str | None = None
    supabase_key: str | None = None

    # JWT Authentication Configuration (Phase 9)
    jwt_secret_key: str = "your-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expiration_hours: int = 24
    jwt_refresh_expiration_days: int = 7

    class Config:
        env_file = str(ENV_FILE)
        case_sensitive = False
        # Extra allow to support additional environment variables
        extra = "allow"


@lru_cache()
def get_settings() -> Settings:
    """
    Get application settings as a singleton.
    Uses caching to avoid reloading from environment on every call.
    """
    return Settings()
