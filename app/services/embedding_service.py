"""
Embedding service for DocuMind.
Uses ChromaDB's built-in DefaultEmbeddingFunction (lightweight, no torch/transformers).
"""

import logging
from typing import List
from chromadb.utils import embedding_functions

logger = logging.getLogger(__name__)

# Use ChromaDB's lightweight DefaultEmbeddingFunction
# This doesn't require torch, transformers, or any GPU packages
_embeddings_model = None


def _get_model():
    """Get or initialize the embedding function."""
    global _embeddings_model
    if _embeddings_model is not None:
        return _embeddings_model

    try:
        logger.info("Loading ChromaDB DefaultEmbeddingFunction...")
        _embeddings_model = embedding_functions.DefaultEmbeddingFunction()
        logger.info("✅ Embedding function initialized (lightweight, no torch needed)")
        return _embeddings_model
    except Exception as exc:
        logger.error("Failed to load embedding function: %s", exc)
        raise RuntimeError(f"Failed to load embedding function: {exc}") from exc


def create_embeddings(texts: List[str]) -> List[List[float]]:
    """
    Create embeddings for a list of text chunks.
    Uses ChromaDB's DefaultEmbeddingFunction (lightweight).
    """
    if not texts:
        raise ValueError("Texts list cannot be empty")

    embedding_fn = _get_model()
    embeddings = embedding_fn(texts)
    return embeddings


def create_query_embedding(query: str) -> List[float]:
    """
    Create a single embedding for a query string.
    Uses ChromaDB's DefaultEmbeddingFunction (lightweight).
    """
    if not query or not isinstance(query, str):
        raise ValueError("Query must be a non-empty string")

    embedding_fn = _get_model()
    embedding = embedding_fn([query])[0]  # Get first result from batch
    return embedding
