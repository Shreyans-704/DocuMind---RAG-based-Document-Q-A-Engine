"""
End-to-end RAG orchestration for DocuMind.
Provides a single, clean pipeline for ingesting documents and answering queries.

Answer pipeline: question → query embedding → Chroma retrieval →
relevance gate (RAG_MIN_SIMILARITY) → context construction → Gemini.
Chunks below the threshold never reach the LLM; with no passing chunk
the function returns a grounded not-found answer WITHOUT calling Gemini.
"""

from typing import Dict, List, Optional
from uuid import uuid4
import logging
import os
import time

from app.core.config import get_settings
from app.services.pdf_service import extract_pages, extract_text
from app.services.chunk_service import split_text, split_pages
from app.services.embedding_service import create_embeddings, create_query_embedding
from app.services.vector_service import store_chunks, retrieve_chunks
from app.services.llm_service import generate_answer_async as generate_answer

logger = logging.getLogger(__name__)
DEFAULT_COLLECTION = "documents"

# Grounded refusal used when nothing relevant is retrieved (no Gemini call).
# The Gemini prompt instructs the same sentence for absent answers.
NO_CONTEXT_ANSWER = "I couldn't find information about that in the uploaded document."


def generate_doc_id() -> str:
    """Generate a stable doc_id for new ingests."""
    return str(uuid4())


async def ingest_document(file_path: str, doc_id: str, filename: Optional[str] = None) -> Dict:
    """
    Run the upload pipeline: extract → chunk → embed → store.

    Uses per-page extraction so every chunk carries page metadata,
    and explicit embeddings so document vectors always match query vectors.

    Returns metadata needed by callers. Raises PDFProcessingError /
    ValueError / RuntimeError on failure - never returns a false success.
    """
    started = time.time()
    logger.info("Ingest start: doc_id=%s path=%s", doc_id, file_path)
    if filename is None:
        filename = os.path.basename(file_path)

    pages = await extract_pages(file_path)
    total_pages = pages[-1][0]
    text = "\n".join(f"--- Page {num} ---\n{t}" for num, t in pages)
    logger.info("Ingest extracted %s characters from %s pages", len(text), total_pages)

    chunks, metadatas = await split_pages(pages, doc_id=doc_id, filename=filename)
    logger.info("Ingest created %s chunks", len(chunks))

    embeddings = create_embeddings(chunks)
    stored = store_chunks(
        doc_id, chunks, embeddings,
        collection_name=DEFAULT_COLLECTION, metadatas=metadatas,
    )
    if stored != len(chunks):
        raise RuntimeError(
            f"Vector store wrote {stored} chunks but {len(chunks)} were produced"
        )
    logger.info(
        "Ingest finished: doc_id=%s chunks=%s pages=%s time=%.1fs",
        doc_id, stored, total_pages, time.time() - started,
    )

    return {
        "doc_id": doc_id,
        "text": text,
        "pages": total_pages,
        "chunks": chunks,
        "chunks_count": len(chunks),
        "text_length": len(text),
        "text_preview": text[:500],
    }


def build_context(chunks: List[Dict]) -> str:
    """
    Build the bounded Gemini context from relevance-passing chunks.

    Each block carries Page/Source metadata. Embeddings, vector IDs,
    database internals, and secrets are never included. Context is
    bounded by top_k (Q&A schema caps at 5 chunks of ~500 chars).
    """
    parts: List[str] = []
    for chunk in chunks:
        content = chunk.get("content", "")
        parts.append(
            f"[Source {chunk.get('rank')} | Page {chunk.get('page', 0)} | "
            f"{chunk.get('filename', '')}]\n{content}"
        )
    return "\n\n".join(parts)


def filter_by_relevance(chunks: List[Dict], min_similarity: float) -> List[Dict]:
    """Keep chunks at/above the similarity threshold, preserving rank order."""
    return [
        c for c in chunks if (c.get("similarity_score") or 0) >= min_similarity
    ]


async def retrieve_relevant(
    question: str, doc_id: Optional[str], top_k: int = 3
) -> Dict:
    """
    Shared retrieval + relevance stage for sync AND streaming answer paths.

    Returns {"retrieved", "passing", "scores", "min_similarity"} where
    "passing" holds chunks at/above RAG_MIN_SIMILARITY in rank order.
    Raises ValueError (bad input) or RuntimeError (vector store failure).
    """
    settings = get_settings()
    min_similarity = settings.rag_min_similarity
    if not question or not isinstance(question, str) or not question.strip():
        raise ValueError("Question must be a non-empty string")
    question = question.strip()
    if top_k < 1:
        raise ValueError("top_k must be >= 1")

    logger.info("[QUERY] question=%.100s doc_id=%s top_k=%s", question, doc_id, top_k)

    query_embedding = create_query_embedding(question)
    try:
        search_results = retrieve_chunks(
            query_embedding,
            doc_id=doc_id,
            top_k=top_k,
            collection_name=DEFAULT_COLLECTION,
        )
    except ValueError:
        raise
    except Exception as e:
        logger.error("[QUERY] Vector store failure: %s", str(e)[:200])
        raise RuntimeError(f"Vector store unavailable: {str(e)[:150]}") from e

    retrieved = search_results.get("results", [])
    scores = [round(c.get("similarity_score", 0), 3) for c in retrieved]
    passing = filter_by_relevance(retrieved, min_similarity)
    logger.info(
        "[QUERY] retrieved=%s scores=%s passing(>=%.2f)=%s doc_id=%s",
        len(retrieved),
        scores,
        min_similarity,
        len(passing),
        doc_id,
    )
    return {
        "question": question,
        "retrieved": retrieved,
        "passing": passing,
        "scores": scores,
        "min_similarity": min_similarity,
    }


def build_sources(chunks: List[Dict]) -> List[Dict]:
    """
    Build API source entries with citation metadata (shared by /ask and
    streaming metadata events). "similarity" is kept for backward
    compatibility; "score" is the numeric citation field.
    """
    sources: List[Dict] = []
    for chunk in chunks:
        content = chunk.get("content", "")
        sources.append(
            {
                "rank": chunk.get("rank"),
                "document_id": chunk.get("document_id"),
                "chunk_index": chunk.get("chunk_index"),
                "filename": chunk.get("filename", ""),
                "page": chunk.get("page", 0),
                "similarity": chunk.get("similarity_score"),
                "score": chunk.get("similarity_score"),
                "preview": content[:120],
            }
        )
    return sources


async def answer_question(question: str, doc_id: Optional[str], top_k: int = 3) -> Dict:
    """
    Run the query pipeline: retrieve → relevance gate → build context → LLM.

    Returns a dict with answer, context_used, sources (rank, document_id,
    chunk_index, filename, page, similarity, score, preview),
    retrieved_chunks, status ("success" | "no_context"), gemini_called,
    and model. Raises ValueError (bad input), Gemini* errors (LLM
    failures), RuntimeError (vector store failures) - never generic 500s
    from here; routes map them.
    """
    settings = get_settings()
    gated = await retrieve_relevant(question, doc_id, top_k)
    question = gated["question"]
    passing = gated["passing"]

    if not passing:
        logger.info("[QUERY] No chunk passed the relevance gate - no Gemini call")
        return {
            "answer": NO_CONTEXT_ANSWER,
            "context_used": 0,
            "sources": [],
            "retrieved_chunks": [],
            "status": "no_context",
            "gemini_called": False,
            "model": None,
        }

    context = build_context(passing)
    sources = build_sources(passing)

    provider = (settings.llm_provider or "gemini").lower()
    model = settings.gemini_model if provider == "gemini" else "ollama"
    started = time.time()
    answer = await generate_answer(context, question)
    logger.info(
        "[QUERY] LLM generated (model=%s chunks=%s time=%.1fs)",
        model,
        len(passing),
        time.time() - started,
    )

    return {
        "answer": answer,
        "context_used": len(passing),
        "sources": sources,
        "retrieved_chunks": passing,
        "status": "success",
        "gemini_called": True,
        "model": model,
    }
