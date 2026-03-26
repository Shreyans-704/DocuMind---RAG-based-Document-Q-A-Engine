"""
Redis cache configuration and connection management.
Handles connection pooling, connection health checks, and graceful fallback.

Phase 10: Caching layer for improved performance.
"""

import redis
import logging
from typing import Optional
from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Global Redis client instance (singleton)
_redis_client: Optional[redis.Redis] = None


def get_redis_client() -> Optional[redis.Redis]:
    """
    Get or create the Redis client singleton.
    
    Returns:
        redis.Redis instance or None if Redis is not configured or unavailable
    
    Features:
    - Connection pooling with configurable pool size
    - Auto-reconnection on stale connections
    - Graceful fallback if Redis is unavailable
    - Configurable timeout for connection attempts
    
    Examples:
        >>> client = get_redis_client()
        >>> if client:
        ...     value = client.get("key")
    """
    global _redis_client
    
    if _redis_client is not None:
        return _redis_client
    
    try:
        settings = get_settings()
        
        # If Redis URL not configured, return None (caching disabled)
        if not settings.redis_url:
            logger.warning("[CACHE] Redis URL not configured. Caching disabled.")
            return None
        
        # Create Redis client with connection pool
        _redis_client = redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=5,
            socket_keepalive=True,
            socket_keepalive_options={
                1: (1, 3),  # TCP_KEEPIDLE and TCP_KEEPINTVL (Unix)
                9: 1,       # TCP_KEEPCNT (Unix)
            } if hasattr(socket, 'TCP_KEEPIDLE') else None,
            health_check_interval=30,
            max_connections=10,
            retry_on_timeout=True,
        )
        
        # Test connection
        _redis_client.ping()
        logger.info("[CACHE] Redis client initialized successfully")
        
        return _redis_client
        
    except redis.ConnectionError as e:
        logger.error(f"[CACHE] Failed to connect to Redis: {str(e)}")
        _redis_client = None
        return None
    except redis.RedisError as e:
        logger.error(f"[CACHE] Redis error: {str(e)}")
        _redis_client = None
        return None
    except Exception as e:
        logger.error(f"[CACHE] Unexpected error initializing Redis: {str(e)}")
        _redis_client = None
        return None


def close_redis_client():
    """
    Close the Redis connection gracefully.
    
    Call this during application shutdown to properly close Redis connections.
    """
    global _redis_client
    
    if _redis_client is not None:
        try:
            _redis_client.close()
            logger.info("[CACHE] Redis client closed")
        except Exception as e:
            logger.error(f"[CACHE] Error closing Redis client: {str(e)}")
        finally:
            _redis_client = None


def is_redis_available() -> bool:
    """
    Check if Redis is available and ready.
    
    Returns:
        bool: True if Redis client is available and responding
    
    Examples:
        >>> if is_redis_available():
        ...     cache_response(key, value)
    """
    try:
        client = get_redis_client()
        if client is None:
            return False
        
        # Perform health check
        client.ping()
        return True
    except Exception as e:
        logger.debug(f"[CACHE] Redis health check failed: {str(e)}")
        return False


def reset_redis():
    """
    Reset the Redis client connection.
    
    Useful for testing or recovering from connection errors.
    """
    global _redis_client
    
    try:
        if _redis_client is not None:
            _redis_client.close()
    except Exception as e:
        logger.warning(f"[CACHE] Error closing Redis during reset: {str(e)}")
    
    _redis_client = None
    logger.info("[CACHE] Redis client reset")
