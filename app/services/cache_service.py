"""
Cache service for DocuMind.
Handles caching of query responses and embeddings with TTL management.

Phase 10: Provides fast response retrieval and embedding caching.
"""

import json
import hashlib
import logging
from typing import Optional, Dict, Any
from datetime import datetime
from app.core.cache import get_redis_client, is_redis_available
from app.models.schemas import QueryResponse

logger = logging.getLogger(__name__)


def generate_cache_key(
    question: str,
    user_id: Optional[int] = None,
    doc_id: Optional[str] = None,
    prefix: str = "query"
) -> str:
    """
    Generate a consistent cache key using SHA256 hash.
    
    Args:
        question: The user's question
        user_id: Authenticated user ID (for user-scoped caching)
        doc_id: Optional document ID (for document-scoped caching)
        prefix: Cache key prefix (query, embedding, etc.)
    
    Returns:
        Cache key in format: {prefix}:{hash}:{user_id}:{doc_id}
    
    Examples:
        >>> key = generate_cache_key("What is AI?", user_id=1, doc_id="doc123")
        >>> key
        "query:abc123...:{1}:doc123"
    """
    # Create normalized cache key from question
    normalized = f"{question.lower().strip()}:{user_id}:{doc_id}"
    key_hash = hashlib.sha256(normalized.encode()).hexdigest()[:16]
    
    # Create structured cache key
    cache_key = f"{prefix}:{key_hash}"
    if user_id is not None:
        cache_key += f":{user_id}"
    if doc_id is not None:
        cache_key += f":{doc_id}"
    
    return cache_key


async def get_cached_query(
    question: str,
    user_id: Optional[int] = None,
    doc_id: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Retrieve cached query response.
    
    Args:
        question: The user's question
        user_id: Authenticated user ID
        doc_id: Optional document ID filter
    
    Returns:
        Cached response dict or None if not found/expired
    
    Examples:
        >>> cached = await get_cached_query("What is machine learning?", user_id=1)
        >>> if cached:
        ...     return cached  # Skip expensive processing
    """
    if not is_redis_available():
        logger.debug("[CACHE] Redis not available, skipping cache read")
        return None
    
    try:
        client = get_redis_client()
        if client is None:
            return None
        
        cache_key = generate_cache_key(question, user_id, doc_id, prefix="query")
        
        # Retrieve from cache
        cached_data = client.get(cache_key)
        
        if cached_data is None:
            logger.debug(f"[CACHE] Cache miss for key: {cache_key}")
            return None
        
        # Parse JSON response
        cached_response = json.loads(cached_data)
        logger.info(f"[CACHE] Cache hit for key: {cache_key}")
        
        return cached_response
        
    except json.JSONDecodeError as e:
        logger.error(f"[CACHE] Failed to parse cached data: {str(e)}")
        return None
    except Exception as e:
        logger.error(f"[CACHE] Error retrieving from cache: {str(e)}")
        return None


async def cache_query_response(
    question: str,
    response: Dict[str, Any],
    user_id: Optional[int] = None,
    doc_id: Optional[str] = None,
    ttl_seconds: int = 86400  # 24 hours default
) -> bool:
    """
    Cache a query response with TTL.
    
    Args:
        question: The user's question
        response: Full response dict to cache
        user_id: Authenticated user ID
        doc_id: Optional document ID
        ttl_seconds: Time-to-live in seconds (default: 24 hours)
    
    Returns:
        bool: True if cached successfully, False otherwise
    
    Examples:
        >>> success = await cache_query_response(
        ...     "What is AI?",
        ...     response_dict,
        ...     user_id=1,
        ...     ttl_seconds=86400
        ... )
    """
    if not is_redis_available():
        logger.debug("[CACHE] Redis not available, skipping cache write")
        return False
    
    try:
        client = get_redis_client()
        if client is None:
            return False
        
        cache_key = generate_cache_key(question, user_id, doc_id, prefix="query")
        
        # Add cache metadata
        response["_cached_at"] = datetime.utcnow().isoformat()
        response["_cache_key"] = cache_key
        
        # Serialize to JSON
        cached_data = json.dumps(response)
        
        # Store in Redis with TTL
        client.setex(cache_key, ttl_seconds, cached_data)
        logger.info(f"[CACHE] Cached response for key: {cache_key} (TTL: {ttl_seconds}s)")
        
        return True
        
    except json.JSONEncodeError as e:
        logger.error(f"[CACHE] Failed to serialize response: {str(e)}")
        return False
    except Exception as e:
        logger.error(f"[CACHE] Error caching response: {str(e)}")
        return False


async def get_cached_embedding(
    doc_id: str,
    question: str
) -> Optional[Dict[str, Any]]:
    """
    Retrieve cached embedding vectors for a question in a document.
    
    Args:
        doc_id: Document ID
        question: Question that was embedded
    
    Returns:
        Cached embedding dict with vectors or None if not found
    
    Structure:
        {
            "embedding_vector": [...],
            "doc_id": "doc123",
            "question_hash": "abc...",
            "model": "text-embedding-3-small",
            "cached_at": "2024-03-24T...",
            "retrieved_chunks": [...]
        }
    """
    if not is_redis_available():
        logger.debug("[CACHE] Redis not available, skipping embedding cache read")
        return None
    
    try:
        client = get_redis_client()
        if client is None:
            return None
        
        cache_key = generate_cache_key(question, doc_id=doc_id, prefix="embedding")
        
        cached_data = client.get(cache_key)
        if cached_data is None:
            logger.debug(f"[CACHE] Embedding cache miss for: {cache_key}")
            return None
        
        cached_embedding = json.loads(cached_data)
        logger.info(f"[CACHE] Embedding cache hit for: {cache_key}")
        
        return cached_embedding
        
    except json.JSONDecodeError as e:
        logger.error(f"[CACHE] Failed to parse cached embedding: {str(e)}")
        return None
    except Exception as e:
        logger.error(f"[CACHE] Error retrieving embedding from cache: {str(e)}")
        return None


async def cache_embedding(
    doc_id: str,
    question: str,
    embedding_data: Dict[str, Any],
    ttl_seconds: int = 604800  # 7 days default
) -> bool:
    """
    Cache embedding vectors with TTL.
    
    Args:
        doc_id: Document ID
        question: Question that was embedded
        embedding_data: Dict containing vectors and metadata
        ttl_seconds: Time-to-live in seconds (default: 7 days)
    
    Returns:
        bool: True if cached successfully, False otherwise
    """
    if not is_redis_available():
        logger.debug("[CACHE] Redis not available, skipping embedding cache write")
        return False
    
    try:
        client = get_redis_client()
        if client is None:
            return False
        
        cache_key = generate_cache_key(question, doc_id=doc_id, prefix="embedding")
        
        # Add cache metadata
        embedding_data["_cached_at"] = datetime.utcnow().isoformat()
        embedding_data["_cache_key"] = cache_key
        
        cached_data = json.dumps(embedding_data)
        client.setex(cache_key, ttl_seconds, cached_data)
        
        logger.info(f"[CACHE] Cached embedding for: {cache_key} (TTL: {ttl_seconds}s)")
        return True
        
    except json.JSONEncodeError as e:
        logger.error(f"[CACHE] Failed to serialize embedding: {str(e)}")
        return False
    except Exception as e:
        logger.error(f"[CACHE] Error caching embedding: {str(e)}")
        return False


async def invalidate_document_cache(doc_id: str) -> bool:
    """
    Invalidate all cached entries for a specific document.
    
    Called when a document is updated or deleted to ensure cache freshness.
    
    Args:
        doc_id: Document ID to invalidate
    
    Returns:
        bool: True if invalidation successful
    
    Examples:
        >>> await invalidate_document_cache("doc123")
    """
    if not is_redis_available():
        logger.debug("[CACHE] Redis not available, skipping invalidation")
        return False
    
    try:
        client = get_redis_client()
        if client is None:
            return False
        
        # Find and delete all keys for this document
        pattern = f"*:{doc_id}"
        keys = client.keys(pattern)
        
        if keys:
            deleted_count = client.delete(*keys)
            logger.info(f"[CACHE] Invalidated {deleted_count} cache entries for doc: {doc_id}")
        else:
            logger.debug(f"[CACHE] No cache entries found for doc: {doc_id}")
        
        return True
        
    except Exception as e:
        logger.error(f"[CACHE] Error invalidating cache for doc {doc_id}: {str(e)}")
        return False


async def clear_cache() -> bool:
    """
    Clear all cache entries (use with caution, typically for testing).
    
    Returns:
        bool: True if cleared successfully
    """
    if not is_redis_available():
        logger.warning("[CACHE] Redis not available, cannot clear cache")
        return False
    
    try:
        client = get_redis_client()
        if client is None:
            return False
        
        # Get all keys and delete them
        keys = client.keys("query:*") + client.keys("embedding:*")
        
        if keys:
            deleted_count = client.delete(*keys)
            logger.warning(f"[CACHE] Cleared {deleted_count} cache entries")
        else:
            logger.info("[CACHE] No cache entries to clear")
        
        return True
        
    except Exception as e:
        logger.error(f"[CACHE] Error clearing cache: {str(e)}")
        return False


async def get_cache_stats() -> Dict[str, Any]:
    """
    Get cache statistics and health information.
    
    Returns:
        Dict with cache stats:
        - available: bool (Redis available)
        - query_cache_entries: int (count of cached queries)
        - embedding_cache_entries: int (count of cached embeddings)
        - memory_usage: str (Redis memory usage)
        - status: str (health status)
    """
    try:
        if not is_redis_available():
            return {
                "available": False,
                "status": "Redis not available",
                "query_cache_entries": 0,
                "embedding_cache_entries": 0,
            }
        
        client = get_redis_client()
        if client is None:
            return {
                "available": False,
                "status": "Redis client not initialized",
                "query_cache_entries": 0,
                "embedding_cache_entries": 0,
            }
        
        # Get stats
        info = client.info("memory")
        query_keys = len(client.keys("query:*"))
        embedding_keys = len(client.keys("embedding:*"))
        
        return {
            "available": True,
            "status": "healthy",
            "query_cache_entries": query_keys,
            "embedding_cache_entries": embedding_keys,
            "total_cache_entries": query_keys + embedding_keys,
            "memory_usage_mb": round(info.get("used_memory", 0) / 1024 / 1024, 2),
            "max_memory_mb": round(info.get("maxmemory", 0) / 1024 / 1024, 2),
        }
        
    except Exception as e:
        logger.error(f"[CACHE] Error getting cache stats: {str(e)}")
        return {
            "available": False,
            "status": f"Error: {str(e)}",
            "query_cache_entries": 0,
            "embedding_cache_entries": 0,
        }
