"""
Vector storage service for DocuMind built on ChromaDB.

Design rules:
- One shared PersistentClient (singleton, lazy) - never a client per request.
- One shared embedding function from embedding_service, used for the
  collection configuration AND all document/query embeddings, so the
  two paths can never silently diverge.
- Embeddings are always passed explicitly (plain list[float]); the
  implicit Chroma auto-embed path is never relied upon.
- Chunk IDs are deterministic per document (`{doc_id}_chunk_{idx}`) and
  writes use upsert, so retries or duplicate uploads of the same doc_id
  cannot corrupt the collection.
- Persistence is automatic with PersistentClient (no manual persist call).
"""

import logging
import os
import time
from typing import Dict, List, Optional

import chromadb

from app.core.config import get_settings
from app.services.embedding_service import get_embedding_function

logger = logging.getLogger(__name__)

DEFAULT_COLLECTION = "documents"

_chroma_client = None


def _client():
    """Get or create the shared PersistentClient (singleton)."""
    global _chroma_client
    if _chroma_client is not None:
        return _chroma_client

    settings = get_settings()
    os.makedirs(settings.chroma_db_path, exist_ok=True)
    started = time.time()
    _chroma_client = chromadb.PersistentClient(path=settings.chroma_db_path)
    logger.info(
        "ChromaDB client ready: path=%s init_time=%.1fs",
        settings.chroma_db_path,
        time.time() - started,
    )
    return _chroma_client


def reset_client_for_tests() -> None:
    """Drop the cached client so tests can simulate a process restart."""
    global _chroma_client
    _chroma_client = None


def _collection(collection_name: str = DEFAULT_COLLECTION):
    """
    Get or create a collection bound to the shared embedding function.

    Passing the embedding function explicitly guarantees the collection
    interprets vectors exactly as embedding_service produces them.
    """
    client = _client()
    return client.get_or_create_collection(
        name=collection_name,
        embedding_function=get_embedding_function(),
        metadata={"hnsw:space": "cosine"},
    )


def store_chunks(
    doc_id: str,
    chunks: List[str],
    embeddings: List[List[float]],
    collection_name: str = DEFAULT_COLLECTION,
    metadatas: Optional[List[Dict]] = None,
) -> int:
    """
    Insert (upsert) document chunks with explicit embeddings.

    Args:
        doc_id: Owning document ID (also stored in every chunk's metadata).
        chunks: Chunk texts (non-empty).
        embeddings: One embedding per chunk, same order, plain lists.
        collection_name: Target collection (default "documents").
        metadatas: Optional per-chunk metadata. Each entry is merged over
            defaults {document_id, chunk_index, page, filename}.

    Returns:
        Number of chunks stored.

    Raises:
        ValueError: On missing/empty inputs or embedding count mismatch.
    """
    if not doc_id or not chunks:
        raise ValueError("doc_id and chunks are required")
    if not embeddings:
        raise ValueError(
            "embeddings are required - refusing implicit auto-embed so "
            "document and query vectors cannot diverge"
        )
    if len(embeddings) != len(chunks):
        raise ValueError(
            f"Embedding count ({len(embeddings)}) must match chunk count ({len(chunks)})"
        )

    col = _collection(collection_name)

    ids: List[str] = []
    documents: List[str] = []
    final_metadatas: List[Dict] = []
    for idx, chunk in enumerate(chunks):
        ids.append(f"{doc_id}_chunk_{idx}")
        documents.append(chunk)
        base = {"document_id": doc_id, "chunk_index": idx, "page": 0, "filename": ""}
        if metadatas and idx < len(metadatas):
            base.update({k: v for k, v in metadatas[idx].items() if v is not None})
        base["document_id"] = doc_id
        base["chunk_index"] = idx
        final_metadatas.append(base)

    emb_dim = len(embeddings[0]) if embeddings else 0
    logger.info(
        "Storing %s chunks into collection '%s' (doc_id=%s embedding_dim=%s)",
        len(ids),
        collection_name,
        doc_id,
        emb_dim,
    )
    try:
        # Upsert: deterministic IDs make retries idempotent instead of corrupting.
        col.upsert(ids=ids, embeddings=embeddings, documents=documents, metadatas=final_metadatas)
    except Exception as exc:
        logger.error(
            "Failed to store chunks for doc_id=%s in collection '%s': %s",
            doc_id,
            collection_name,
            exc,
            exc_info=True,
        )
        raise
    logger.info(
        "Stored %s chunks for document %s (collection count=%s)",
        len(ids),
        doc_id,
        col.count(),
    )
    return len(ids)


def _exact_doc_results(col, doc_id: str, query_embedding, top_k: int) -> Dict:
    """
    Exact doc-scoped retrieval without the ANN index.

    Fetches every chunk of doc_id via col.get() (exact metadata match) and
    ranks by cosine similarity in Python. Returns a col.query()-shaped dict
    so downstream code is unchanged. Empty when the doc has no vectors.
    """
    import math

    got = col.get(
        where={"document_id": {"$eq": doc_id}},
        limit=10000,
        include=["documents", "metadatas", "embeddings"],
    )
    ids = got.get("ids", []) if got else []
    if not ids:
        return {"ids": [[]], "distances": [[]], "documents": [[]], "metadatas": [[]]}

    q = [float(x) for x in query_embedding]
    q_norm = math.sqrt(sum(x * x for x in q)) or 1.0
    scored = []
    documents = got.get("documents", []) or []
    metadatas = got.get("metadatas", []) or []
    embeddings = got.get("embeddings", []) or []
    for i, chunk_id in enumerate(ids):
        vec = [float(x) for x in (embeddings[i] if i < len(embeddings) else [])]
        if not vec:
            continue
        denom = q_norm * (math.sqrt(sum(x * x for x in vec)) or 1.0)
        similarity = sum(a * b for a, b in zip(q, vec)) / denom
        scored.append((similarity, i))
    scored.sort(key=lambda s: s[0], reverse=True)
    top = scored[: max(1, top_k)]

    return {
        "ids": [[ids[i] for _, i in top]],
        "distances": [[1.0 - sim for sim, _ in top]],
        "documents": [[documents[i] if i < len(documents) else "" for _, i in top]],
        "metadatas": [[metadatas[i] if i < len(metadatas) else {} for _, i in top]],
    }


def retrieve_chunks(
    query_embedding: List[float],
    doc_id: Optional[str] = None,
    top_k: int = 3,
    collection_name: str = DEFAULT_COLLECTION,
) -> Dict:
    """
    Query the collection with an explicit query embedding.

    Args:
        query_embedding: Non-empty query vector (plain list).
        doc_id: When set, restrict results to this document's chunks.
        top_k: Number of results (must be >= 1).

    Returns:
        {"results": [{rank, chunk_id, similarity_score, document_id,
        chunk_index, page, filename, content}]}. similarity_score is
        cosine similarity derived from hnsw cosine distance.
    """
    if query_embedding is None or len(query_embedding) == 0:
        raise ValueError("query_embedding is required")
    if top_k < 1:
        raise ValueError("top_k must be >= 1")

    col = _collection(collection_name)
    # Exact-match metadata filter - never mix documents when doc_id is set.
    where_filter = {"document_id": {"$eq": doc_id}} if doc_id else None

    results = col.query(
        query_embeddings=[list(query_embedding)],
        n_results=top_k,
        where=where_filter,
    )

    # Fallback for doc-scoped queries: the ANN index can intermittently
    # miss freshly written vectors on churn-heavy collections (observed
    # ~10-30% miss rate in rapid store→query→delete loops against a
    # tombstone-heavy collection; never in normal upload→query flows).
    # col.get() bypasses ANN and reads the exact doc slice, which is then
    # ranked by cosine similarity in Python - deterministic and still
    # strictly isolated to doc_id. Read-only; triggers only on ANN miss.
    if doc_id and (not results or not results.get("ids") or not results["ids"][0]):
        logger.warning(
            "ANN returned no chunks for doc_id=%s - using exact-match fallback",
            doc_id,
        )
        results = _exact_doc_results(col, doc_id, query_embedding, top_k)

    response: Dict = {"results": []}
    if results and results.get("ids") and results["ids"][0]:
        for idx, (chunk_id, distance, document, metadata) in enumerate(
            zip(
                results["ids"][0],
                results["distances"][0],
                results["documents"][0],
                results["metadatas"][0],
            )
        ):
            similarity = 1.0 - float(distance)
            response["results"].append(
                {
                    "rank": idx + 1,
                    "chunk_id": chunk_id,
                    "similarity_score": similarity,
                    "document_id": (metadata or {}).get("document_id"),
                    "chunk_index": (metadata or {}).get("chunk_index"),
                    "page": (metadata or {}).get("page", 0),
                    "filename": (metadata or {}).get("filename", ""),
                    "content": document,
                }
            )
    logger.info(
        "Retrieved %s chunk(s) from collection '%s' (doc_id filter=%s)",
        len(response["results"]),
        collection_name,
        doc_id or "ALL",
    )
    return response


def delete_doc_chunks(doc_id: str, collection_name: str = DEFAULT_COLLECTION) -> int:
    """Delete all vectors for a document. Returns number of IDs removed."""
    if not doc_id:
        raise ValueError("doc_id is required")
    col = _collection(collection_name)
    existing = col.get(where={"document_id": {"$eq": doc_id}}, limit=10000)
    ids = existing.get("ids", []) if existing else []
    if ids:
        col.delete(ids=ids)
        logger.info("Deleted %s vector(s) for doc_id=%s", len(ids), doc_id)
    return len(ids)


def collection_stats(collection_name: str = DEFAULT_COLLECTION) -> dict:
    """Return basic collection statistics (count only - no embeddings loaded)."""
    col = _collection(collection_name)
    return {
        "count": col.count(),
        "name": collection_name,
    }
