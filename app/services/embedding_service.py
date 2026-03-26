"""
Embedding service for DocuMind.
Centralized entry points for generating embeddings for documents and queries.
"""

import logging
from typing import List
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

# Singleton model cache
_embeddings_model: SentenceTransformer | None = None
_MODEL_NAME = "all-MiniLM-L6-v2"


def _get_model() -> SentenceTransformer:
    global _embeddings_model
    if _embeddings_model is not None:
        return _embeddings_model

    try:
        logger.info("Loading embedding model: %s", _MODEL_NAME)
        _embeddings_model = SentenceTransformer(_MODEL_NAME)
        logger.info("Embedding model initialized")
        return _embeddings_model
    except Exception as exc:
        logger.error("Failed to load embedding model: %s", exc)
        raise RuntimeError(f"Failed to load embedding model: {exc}") from exc


def create_embeddings(texts: List[str]) -> List[List[float]]:
    """
    Create embeddings for a list of text chunks.
    """
    if not texts:
        raise ValueError("Texts list cannot be empty")

    model = _get_model()
    embeddings = model.encode(texts, convert_to_tensor=False)
    return [emb.tolist() if hasattr(emb, "tolist") else list(emb) for emb in embeddings]


def create_query_embedding(query: str) -> List[float]:
    """
    Create a single embedding for a query string.
    """
    if not query or not isinstance(query, str):
        raise ValueError("Query must be a non-empty string")

    model = _get_model()
    embedding = model.encode(query, convert_to_tensor=False)
    return embedding.tolist() if hasattr(embedding, "tolist") else list(embedding)
