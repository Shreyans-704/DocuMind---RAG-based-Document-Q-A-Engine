"""
Chunking service for DocuMind.
Provides a single entry point to split long text into reusable chunks.
"""

from langchain_text_splitters import RecursiveCharacterTextSplitter
from typing import List, Tuple
import logging

logger = logging.getLogger(__name__)

# Optional in-memory store for debugging/inspection
_CHUNKS_STORE: dict[str, List[str]] = {}

# Text splitter configuration
_TEXT_SPLITTER = RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=100,
    separators=["\n\n", "\n", " ", ""],
    length_function=len,
)


async def split_text(text: str, doc_id: str | None = None) -> Tuple[List[str], int]:
    """
    Split extracted text into chunks using a consistent splitter.

    Args:
        text: Raw text extracted from a document.
        doc_id: Optional document ID used to persist chunks for debugging endpoints.

    Returns:
        A tuple of (chunks, chunk_count).
    """
    if not text or not isinstance(text, str):
        raise ValueError("Text must be a non-empty string")

    chunks = _TEXT_SPLITTER.split_text(text)
    chunk_count = len(chunks)

    logger.info("Split text into %s chunks (avg len=%s)", chunk_count, len(text) // max(1, chunk_count))

    if doc_id:
        _CHUNKS_STORE[doc_id] = chunks

    return chunks, chunk_count


def get_chunks(doc_id: str) -> List[str] | None:
    """Retrieve cached chunks for a document (debug only)."""
    return _CHUNKS_STORE.get(doc_id)


def get_chunk_stats(doc_id: str) -> dict | None:
    """Return simple statistics for cached chunks."""
    chunks = _CHUNKS_STORE.get(doc_id)
    if not chunks:
        return None

    total_chars = sum(len(c) for c in chunks)
    return {
        "doc_id": doc_id,
        "total_chunks": len(chunks),
        "total_characters": total_chars,
        "average_chunk_size": total_chars // len(chunks),
        "min_chunk_size": min(len(c) for c in chunks),
        "max_chunk_size": max(len(c) for c in chunks),
    }


def list_all_chunks() -> dict:
    """List cached chunks across all documents (debug only)."""
    return {
        doc_id: {
            "chunk_count": len(chunks),
            "total_chars": sum(len(c) for c in chunks),
        }
        for doc_id, chunks in _CHUNKS_STORE.items()
    }
