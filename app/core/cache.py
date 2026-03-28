"""
Redis cache configuration (SAFE MODE - optional Redis).
"""

import logging
from typing import Optional

try:
    import redis
except ImportError:
    redis = None

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_redis_client = None


def get_redis_client():
    global _redis_client

    # If Redis library not installed → disable
    if redis is None:
        logger.warning("[CACHE] Redis library not installed. Caching disabled.")
        return None

    if _redis_client is not None:
        return _redis_client

    try:
        settings = get_settings()

        # If no Redis URL → disable
        if not settings.redis_url:
            logger.warning("[CACHE] Redis URL not configured. Caching disabled.")
            return None

        _redis_client = redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )

        _redis_client.ping()
        logger.info("[CACHE] Redis connected ✅")

        return _redis_client

    except Exception as e:
        logger.warning(f"[CACHE] Redis unavailable: {str(e)}")
        _redis_client = None
        return None


def close_redis_client():
    global _redis_client

    if _redis_client:
        try:
            _redis_client.close()
        except:
            pass
        _redis_client = None


def is_redis_available() -> bool:
    client = get_redis_client()
    if not client:
        return False

    try:
        client.ping()
        return True
    except:
        return False