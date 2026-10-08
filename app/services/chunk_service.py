"""
Chunking service for DocuMind.
Splits extracted text into overlapping chunks for embedding.

Chunking parameters (chunk_size=500, overlap=100) are intentionally
conservative for short documents and Render free-tier memory limits.
Do not change them without re-running retrieval quality tests.
"""

import logging
from typing import Dict, List, Optional, Tuple

try:  # Preferred lightweight package
    from langchain_text_splitters import RecursiveCharacterTextSplitter
except ImportError:  # Fallback for environments with full langchain
    from langchain.text_splitter import RecursiveCharacterTextSplitter

logger = logging.getLogger(__name__)

# Optional in-memory store for debugging/inspection
_CHUNKS_STORE: Dict[str, List[str]] = {}

# Text splitter configuration (kept stable - see module docstring)
CHUNK_SIZE = 500
CHUNK_OVERLAP = 100
_TEXT_SPLITTER = RecursiveCharacterTextSplitter(
    chunk_size=CHUNK_SIZE,
    chunk_overlap=CHUNK_OVERLAP,
    separators=["\n\n", "\n", " ", ""],
    length_function=len,
)


async def split_text(text: str, doc_id: Optional[str] = None) -> Tuple[List[str], int]:
    """
    Split extracted text into chunks using a consistent splitter.

    Args:
        text: Raw text extracted from a document.
        doc_id: Optional document ID used to persist chunks for debugging endpoints.

    Returns:
        A tuple of (chunks, chunk_count). chunk_count is always > 0.

    Raises:
        ValueError: If text is empty/whitespace-only or no chunks could be produced.
    """
    if not text or not isinstance(text, str) or not text.strip():
        raise ValueError("Text must be a non-empty string - refusing to chunk empty content")

    chunks = _TEXT_SPLITTER.split_text(text)
    # Drop degenerate empty chunks the splitter may emit for separator-only input
    chunks = [c for c in chunks if c and c.strip()]
    if not chunks:
        raise ValueError("Chunking produced no usable chunks from the provided text")

    logger.info(
        "Split text into %s chunks (chars=%s, avg len=%s)",
        len(chunks),
        len(text),
        len(text) // len(chunks),
    )

    if doc_id:
        _CHUNKS_STORE[doc_id] = chunks

    return chunks, len(chunks)


async def split_pages(
    pages: List[Tuple[int, str]],
    doc_id: Optional[str] = None,
    filename: Optional[str] = None,
) -> Tuple[List[str], List[Dict]]:
    """
    Chunk per-page extracted text while preserving page metadata.

    Each page is chunked independently so chunks never straddle page
    boundaries, then concatenated with a global chunk_index.

    Args:
        pages: List of (page_number, page_text) tuples (1-based page numbers).
        doc_id: Document ID attached to every chunk's metadata.
        filename: Original filename attached to every chunk's metadata.

    Returns:
        Tuple of (chunks, metadatas). metadatas[i] describes chunks[i] with
        keys: document_id, chunk_index, page, filename.

    Raises:
        ValueError: If pages contain no usable text.
    """
    if not pages:
        raise ValueError("No pages provided - refusing to chunk empty content")

    chunks: List[str] = []
    metadatas: List[Dict] = []
    for page_num, page_text in pages:
        if not page_text or not page_text.strip():
            continue
        page_chunks = _TEXT_SPLITTER.split_text(page_text)
        page_chunks = [c for c in page_chunks if c and c.strip()]
        for pc in page_chunks:
            metadatas.append(
                {
                    "document_id": doc_id or "",
                    "chunk_index": len(chunks),
                    "page": page_num,
                    "filename": filename or "",
                }
            )
            chunks.append(pc)

    if not chunks:
        raise ValueError("Chunking produced no usable chunks from the provided pages")

    logger.info(
        "Split %s pages into %s chunks (doc_id=%s)",
        len(pages),
        len(chunks),
        doc_id,
    )

    if doc_id:
        _CHUNKS_STORE[doc_id] = chunks

    return chunks, metadatas


def get_chunks(doc_id: str) -> Optional[List[str]]:
    """Retrieve cached chunks for a document (debug only)."""
    return _CHUNKS_STORE.get(doc_id)


def get_chunk_stats(doc_id: str) -> Optional[dict]:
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
