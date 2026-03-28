"""
End-to-end RAG orchestration for DocuMind.
Provides a single, clean pipeline for ingesting documents and answering queries.
"""

from typing import Dict, List, Optional
from uuid import uuid4
import logging

from app.services.pdf_service import extract_text
from app.services.chunk_service import split_text
from app.services.embedding_service import create_query_embedding
from app.services.vector_service import store_chunks, retrieve_chunks
from app.services.llm_service import generate_answer_sync as generate_answer

logger = logging.getLogger(__name__)
DEFAULT_COLLECTION = "documents"


def generate_doc_id() -> str:
    """Generate a stable doc_id for new ingests."""
    return str(uuid4())


async def ingest_document(file_path: str, doc_id: str) -> Dict:
    """
    Run the upload pipeline: extract → chunk → embed → store.
    Returns metadata needed by callers.
    """
    logger.info("[INGEST] ⭐ UPLOAD START doc_id=%s path=%s", doc_id, file_path)
    print(f"[DEBUG] UPLOAD START for doc_id={doc_id}")
    
    text, pages = await extract_text(file_path)
    logger.info("[INGEST] Extracted %s characters", len(text))
    print(f"[DEBUG] TEXT EXTRACTED: {len(text)} chars")
    
    chunks, chunk_count = await split_text(text, doc_id=doc_id)
    logger.info("[INGEST] Created %s chunks", chunk_count)
    print(f"[DEBUG] ✅ CHUNK DONE: {chunk_count} chunks created")
    
    # Let Chroma auto-embed to avoid custom embedding issues
    stored = store_chunks(doc_id, chunks, None, collection_name=DEFAULT_COLLECTION)
    if stored != chunk_count:
        logger.warning(
            "[INGEST] Stored count (%s) differs from chunk count (%s) for doc_id=%s",
            stored,
            chunk_count,
            doc_id,
        )
    print(f"[DEBUG] ✅ EMBEDDING DONE: {stored} chunks stored in vector DB")
    logger.info("[INGEST] ⭐ FINISHED INGEST doc_id=%s stored=%s", doc_id, stored)
    print(f"[DEBUG] UPLOAD COMPLETE for doc_id={doc_id}")

    return {
        "doc_id": doc_id,
        "text": text,
        "pages": pages,
        "chunks": chunks,
        "chunks_count": chunk_count,
        "text_length": len(text),
        "text_preview": text[:500],
    }


async def answer_question(question: str, doc_id: Optional[str], top_k: int = 3) -> Dict:
    """
    Run the query pipeline: retrieve → build context → LLM.
    """
    logger.info("[QUERY] Starting query for doc_id=%s question=%s", doc_id, question)
    print(f"[DEBUG] QUERY START: {question[:50]}...")
    
    if not question or not isinstance(question, str):
        raise ValueError("Question must be a non-empty string")

    query_embedding = create_query_embedding(question)
    search_results = retrieve_chunks(
        query_embedding,
        doc_id=doc_id,
        top_k=top_k,
        collection_name=DEFAULT_COLLECTION,
    )
    chunks = search_results.get("results", [])
    print(f"[DEBUG] RETRIEVED {len(chunks)} chunks from vector DB")

    if not chunks:
        logger.warning("[QUERY] No chunks found for query")
        print(f"[DEBUG] ❌ NO CONTEXT FOUND")
        return {
            "answer": "Answer not found in document",
            "context_used": 0,
            "sources": [],
            "retrieved_chunks": [],
        }

    # Build context once
    context_parts: List[str] = []
    sources: List[Dict] = []
    for chunk in chunks:
        content = chunk.get("content", "")
        context_parts.append(f"[Source {chunk.get('rank')}] {content}")
        sources.append(
            {
                "rank": chunk.get("rank"),
                "document_id": chunk.get("document_id"),
                "chunk_index": chunk.get("chunk_index"),
                "similarity": chunk.get("similarity_score"),
                "preview": content[:120],
            }
        )

    context = "\n\n".join(context_parts)
    print(f"[DEBUG] ✅ GENERATION START: Calling Gemini API")
    logger.info("[QUERY] Starting LLM generation for %d chunks", len(chunks))
    
    answer = generate_answer(context, question)
    logger.info("[QUERY] LLM generation complete")
    print(f"[DEBUG] ✅ GENERATION COMPLETE")

    return {
        "answer": answer,
        "context_used": len(chunks),
        "sources": sources,
        "retrieved_chunks": chunks,
    }
