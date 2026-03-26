"""
Vector storage service for DocuMind built on ChromaDB.
Provides a small surface: store_chunks and retrieve_chunks.
"""

import logging
from typing import List, Dict, Optional
import os
import sys
import chromadb
from app.core.config import get_settings

logger = logging.getLogger(__name__)

_chroma_client = None


def _client():
    global _chroma_client
    if _chroma_client is not None:
        return _chroma_client

    settings = get_settings()
    os.makedirs(settings.chroma_db_path, exist_ok=True)
    _chroma_client = chromadb.PersistentClient(path=settings.chroma_db_path)
    return _chroma_client


def _collection(collection_name: str = "documents"):
    client = _client()
    return client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )


def store_chunks(doc_id: str, chunks: List[str], embeddings: Optional[List[List[float]]], collection_name: str = "documents") -> int:
    if not doc_id or not chunks:
        raise ValueError("doc_id and chunks are required")
    # embeddings can be None; Chroma will auto-embed

    col = _collection(collection_name)

    print("🔥 ENTERED store_chunks()", flush=True)
    sys.stderr.write("🔥 ENTERED store_chunks()\n")
    sys.stderr.flush()
    ids = []
    metadatas = []
    documents = []

    for idx, chunk in enumerate(chunks):
        chunk_id = f"{doc_id}_chunk_{idx}"
        ids.append(chunk_id)
        documents.append(chunk)
        metadatas.append({"document_id": doc_id, "chunk_index": idx})

    emb_dim = len(embeddings[0]) if embeddings and embeddings[0] is not None else 0
    logger.info(
        "[VECTOR] Storing %s chunks into collection '%s' (doc_id=%s) embedding_dim=%s",
        len(ids),
        collection_name,
        doc_id,
        emb_dim,
    )
    try:
        print("🔥 BEFORE ADD", flush=True)
        sys.stderr.write("🔥 BEFORE ADD\n")
        sys.stderr.flush()
        if embeddings is None:
            col.add(ids=ids, documents=documents, metadatas=metadatas)
        else:
            col.add(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)
        print("🔥 AFTER ADD", flush=True)
        sys.stderr.write("🔥 AFTER ADD\n")
        sys.stderr.flush()
    except Exception as exc:
        print("❌ VECTOR ERROR:", exc, flush=True)
        sys.stderr.write(f"❌ VECTOR ERROR: {exc}\n")
        sys.stderr.flush()
        logger.error("[VECTOR] Failed to add chunks to collection '%s': %s", collection_name, exc, exc_info=True)
        raise
    try:
        col.persist()
        logger.info("[VECTOR] Persisted collection '%s' after storing", collection_name)
    except Exception:
        # PersistentClient should handle durability; ignore if persist is unsupported
        logger.debug("[VECTOR] Persist not supported for this collection implementation")

    count_after = col.count()
    print("🔥 COUNT:", count_after, flush=True)
    sys.stderr.write(f"🔥 COUNT: {count_after}\n")
    sys.stderr.flush()
    logger.info(
        "[VECTOR] Stored %s embeddings for document %s (collection count=%s)",
        len(ids),
        doc_id,
        count_after,
    )
    if count_after < len(ids):
        logger.warning(
            "[VECTOR] Collection count (%s) is less than stored ids (%s); storage may have failed",
            count_after,
            len(ids),
        )
    return len(ids)


def retrieve_chunks(query_embedding: List[float], doc_id: Optional[str] = None, top_k: int = 3, collection_name: str = "documents") -> Dict:
    if not query_embedding:
        raise ValueError("query_embedding is required")

    col = _collection(collection_name)
    where_filter = {"document_id": {"$eq": doc_id}} if doc_id else None

    results = col.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        where=where_filter,
    )

    response = {"results": []}
    if results and results.get("ids") and results["ids"][0]:
        for idx, (chunk_id, distance, document, metadata) in enumerate(
            zip(
                results["ids"][0],
                results["distances"][0],
                results["documents"][0],
                results["metadatas"][0],
            )
        ):
            similarity = 1 - distance
            response["results"].append(
                {
                    "rank": idx + 1,
                    "chunk_id": chunk_id,
                    "similarity_score": similarity,
                    "document_id": metadata.get("document_id"),
                    "chunk_index": metadata.get("chunk_index"),
                    "content": document,
                }
            )
    logger.info(
        "[VECTOR] Retrieved %s chunk(s) from collection '%s' (doc_id filter=%s)",
        len(response["results"]),
        collection_name,
        doc_id or "ALL",
    )
    return response


def collection_stats(collection_name: str = "documents") -> dict:
    col = _collection(collection_name)
    return {
        "count": col.count(),
        "name": collection_name,
    }
