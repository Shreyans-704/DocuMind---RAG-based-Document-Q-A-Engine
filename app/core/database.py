"""
Database connection and session management (Phase 8).

Handles SQLAlchemy engine creation, session factory, and database initialization.
"""

import logging
import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import NullPool
from app.core.config import get_settings
from app.models.database import Base

logger = logging.getLogger(__name__)

settings = get_settings()

# Database engine (lazy initialization)
_engine = None
_SessionLocal = None
_fallback_warned = False


def _on_render() -> bool:
    return bool(
        os.getenv("RENDER")
        or os.getenv("RENDER_EXTERNAL_URL")
        or os.getenv("RENDER_SERVICE_ID")
    )


def database_is_fallback() -> bool:
    """True when DATABASE_URL is unset and the SQLite fallback is in use."""
    return not (settings.database_url and settings.database_url.strip())


def resolve_database_url() -> str:
    """Return the configured DATABASE_URL, or a working SQLite fallback.

    A missing DATABASE_URL used to make every upload fail with a 500
    (the deployed Render service had none set). Falling back to a local
    SQLite file keeps upload + Q&A working; on Render /tmp is writable
    and ephemeral, matching the already-ephemeral Chroma vectors.
    Set DATABASE_URL (Render Postgres) for durable storage.
    """
    global _fallback_warned
    configured = (settings.database_url or "").strip()
    if configured:
        return configured
    if not _fallback_warned:
        _fallback_warned = True
        logger.warning(
            "DATABASE_URL is not set; falling back to a local SQLite "
            "file. Uploaded documents will reset on redeploy/restart. "
            "Set DATABASE_URL for durable storage."
        )
    if _on_render():
        return "sqlite:////tmp/documind.db"
    return "sqlite:///./documind.db"


def _normalize_database_url(url: str) -> str:
    """Normalize DATABASE_URL for SQLAlchemy/psycopg2 compatibility.

    - Render/Heroku-style URLs may use ``postgres://`` which SQLAlchemy
      no longer accepts; rewrite to ``postgresql://``.
    - Plain ``postgresql://`` uses the psycopg2 driver by default.
    """
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def _safe_db_label(database_url: str) -> str:
    """Return a log-safe label for a DB URL (never includes credentials)."""
    try:
        if "@" in database_url:
            return database_url.split("@", 1)[1]
        if database_url.startswith("sqlite:"):
            return "sqlite (local file)"
        return "configured (hidden)"
    except Exception:
        return "configured (hidden)"


def get_engine():
    """
    Get or create SQLAlchemy engine.
    
    Returns:
        SQLAlchemy engine instance
        
    """
    global _engine
    
    if _engine is not None:
        return _engine
    
    database_url = _normalize_database_url(resolve_database_url())
    is_sqlite = database_url.startswith("sqlite:")

    if is_sqlite:
        # Make sure the parent directory of the SQLite file exists.
        sqlite_path = database_url[len("sqlite:///"):]
        if sqlite_path and sqlite_path != ":memory:":
            Path(sqlite_path).expanduser().parent.mkdir(
                parents=True, exist_ok=True
            )

    try:
        logger.info(f"Creating database engine for: {_safe_db_label(database_url)}")

        # Create engine (use NullPool to avoid connection pool issues in development)
        _engine = create_engine(
            database_url,
            echo=settings.debug,  # Log SQL statements in debug mode
            pool_pre_ping=True,  # Verify connections before using
            poolclass=NullPool
            if (settings.env == "development" or is_sqlite)
            else None,
            # FastAPI serves requests from multiple threads.
            connect_args={"check_same_thread": False} if is_sqlite else {},
        )

        # Create tables now (idempotent). Startup init runs as a
        # background task, so without this the first upload/login after
        # a cold start can race it and fail with "no such table".
        Base.metadata.create_all(bind=_engine)

        logger.info("Database engine created successfully")
        return _engine
        
    except Exception as e:
        logger.error(f"Failed to create database engine: {str(e)}")
        raise


def get_session_local():
    """
    Get or create session factory.
    
    Returns:
        SQLAlchemy sessionmaker instance
    """
    global _SessionLocal
    
    if _SessionLocal is not None:
        return _SessionLocal
    
    engine = get_engine()
    _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return _SessionLocal


def get_db() -> Session:
    """
    FastAPI dependency for getting database session.
    
    Yields:
        Database session for endpoint handlers
        
    Example:
        @app.get("/users")
        async def get_users(db: Session = Depends(get_db)):
            return db.query(User).all()
    """
    SessionLocal = get_session_local()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """
    Initialize database: create all tables.
    
    Should be called once at application startup.
    
    Raises:
        Exception: If table creation fails
    """
    try:
        logger.info("Initializing database tables...")
        engine = get_engine()
        
        # Create all tables defined in SQLAlchemy models
        Base.metadata.create_all(bind=engine)
        
        logger.info("Database initialization complete")
        
    except Exception as e:
        logger.error(f"Failed to initialize database: {str(e)}", exc_info=True)
        raise


def drop_db() -> None:
    """
    Drop all database tables (WARNING: Destructive!).
    
    Use only in development/testing.
    """
    if settings.env == "production":
        raise RuntimeError("Cannot drop database in production!")
    
    try:
        logger.warning("Dropping all database tables...")
        engine = get_engine()
        Base.metadata.drop_all(bind=engine)
        logger.warning("Database tables dropped")
        
    except Exception as e:
        logger.error(f"Failed to drop database: {str(e)}", exc_info=True)
        raise


def reset_db() -> None:
    """
    Reset database: drop all tables and recreate them.
    
    Use only in development/testing.
    """
    if settings.env == "production":
        raise RuntimeError("Cannot reset database in production!")
    
    logger.warning("Resetting database...")
    drop_db()
    init_db()
    logger.warning("Database reset complete")
