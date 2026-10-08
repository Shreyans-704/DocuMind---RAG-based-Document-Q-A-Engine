"""
Embedding service for DocuMind - single source of truth for embeddings.

Uses ChromaDB's built-in DefaultEmbeddingFunction (ONNX MiniLM-L6-V2):
- lightweight (onnxruntime, no torch/transformers/GPU needed)
- fully local: no network access and no API key required
- the SAME function instance is used for document embeddings,
  query embeddings, and the Chroma collection configuration, so
  document and query vectors can never silently diverge.

Embedding outputs are normalized to plain `list[float]` because
ChromaDB truthiness checks and JSON logging do not handle numpy arrays.
"""

import logging
import time
from typing import List

import numpy as np
from chromadb.utils import embedding_functions

logger = logging.getLogger(__name__)

EXPECTED_MODEL = "ONNX MiniLM-L6-V2 (ChromaDB DefaultEmbeddingFunction)"
EXPECTED_DIMENSION = 384

_embedding_function = None
_embedding_dim: int | None = None


def get_embedding_function():
    """
    Get (lazily initialize) the shared embedding function instance.

    The same instance is handed to ChromaDB collections and used for
    both document and query embeddings.
    """
    global _embedding_function, _embedding_dim
    if _embedding_function is not None:
        return _embedding_function

    started = time.time()
    try:
        logger.info("Loading embedding model: %s ...", EXPECTED_MODEL)
        _embedding_function = embedding_functions.DefaultEmbeddingFunction()
        # Probe dimension once so misconfiguration fails fast with a clear log
        probe = _embedding_function(["embedding dimension probe"])
        _embedding_dim = len(probe[0])
        elapsed = time.time() - started
        logger.info(
            "Embedding model ready: model=%s dimension=%s init_time=%.1fs",
            EXPECTED_MODEL,
            _embedding_dim,
            elapsed,
        )
        if _embedding_dim != EXPECTED_DIMENSION:
            logger.warning(
                "Unexpected embedding dimension %s (expected %s) - "
                "stored and query vectors must share one dimension",
                _embedding_dim,
                EXPECTED_DIMENSION,
            )
        return _embedding_function
    except Exception as exc:
        logger.error("Failed to load embedding model %s: %s", EXPECTED_MODEL, exc)
        raise RuntimeError(f"Failed to load embedding model: {exc}") from exc


def embedding_dimension() -> int:
    """Return the embedding dimension (initializes the model if needed)."""
    get_embedding_function()
    assert _embedding_dim is not None
    return _embedding_dim


def _to_lists(vectors) -> List[List[float]]:
    """Normalize embedding output (lists or numpy arrays) to list[list[float]]."""
    out: List[List[float]] = []
    for v in vectors:
        if isinstance(v, np.ndarray):
            out.append([float(x) for x in v.tolist()])
        else:
            out.append([float(x) for x in v])
    return out


def create_embeddings(texts: List[str]) -> List[List[float]]:
    """
    Create embeddings for a list of text chunks (document path).

    Returns plain lists - never numpy arrays. Logs counts and
    dimension, never document content.
    """
    if not texts:
        raise ValueError("Texts list cannot be empty")

    started = time.time()
    embedding_fn = get_embedding_function()
    embeddings = _to_lists(embedding_fn(list(texts)))
    if len(embeddings) != len(texts):
        raise RuntimeError(
            f"Embedding count mismatch: got {len(embeddings)} for {len(texts)} texts"
        )
    dim = len(embeddings[0]) if embeddings else 0
    logger.info(
        "Embedded %s chunk(s): model=%s dimension=%s time=%.1fs",
        len(embeddings),
        EXPECTED_MODEL,
        dim,
        time.time() - started,
    )
    return embeddings


def create_query_embedding(query: str) -> List[float]:
    """
    Create a single embedding for a query string (query path).

    Uses the identical model as document embeddings. Returns a plain
    list[float] so downstream truthiness checks and ChromaDB stay safe.
    """
    if not query or not isinstance(query, str):
        raise ValueError("Query must be a non-empty string")

    embedding_fn = get_embedding_function()
    embedding = embedding_fn([query])[0]
    if isinstance(embedding, np.ndarray):
        embedding = [float(x) for x in embedding.tolist()]
    else:
        embedding = [float(x) for x in embedding]
    logger.info(
        "Embedded query (%s chars): model=%s dimension=%s",
        len(query),
        EXPECTED_MODEL,
        len(embedding),
    )
    return embedding
