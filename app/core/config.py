"""
Application configuration management.
Loads settings from environment variables using Pydantic v1.
"""

import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic import BaseSettings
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
    port: int = 10000   # 🔥 IMPORTANT FIX
    api_version: str = "v1"
    api_title: str = "DocuMind"
    api_description: str = "RAG-based Document Q&A Engine"

    # Database Configuration
    database_url: Optional[str] = None

    # Redis Configuration
    redis_url: Optional[str] = None
    redis_cache_ttl_seconds: int = 86400
    redis_embedding_ttl_seconds: int = 604800
    redis_enabled: bool = True

    # Vector DB
    chroma_db_path: str = "./data/chroma_db"

    # Supabase
    supabase_url: Optional[str] = None
    supabase_key: Optional[str] = None

    # JWT
    jwt_secret_key: str = "your-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expiration_hours: int = 24
    jwt_refresh_expiration_days: int = 7

    class Config:
        env_file = str(ENV_FILE)
        case_sensitive = False
        extra = "allow"


@lru_cache()
def get_settings() -> Settings:
    return Settings()