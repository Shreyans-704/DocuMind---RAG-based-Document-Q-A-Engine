"""
Pydantic models and schemas for DocuMind API requests and responses.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class UploadResponse(BaseModel):
    """
    Response model for file upload endpoint.
    Contains metadata about the uploaded and processed document.
    """

    id: str = Field(..., description="Database document ID for polling")
    doc_id: str = Field(..., description="Unique document identifier")
    filename: str = Field(..., description="Original filename of the uploaded document")
    file_size: int = Field(..., description="File size in bytes")
    extracted_text_length: int = Field(
        ..., description="Length of extracted text in characters"
    )
    text_preview: str = Field(
        ..., description="First 500 characters of extracted text"
    )
    pages_count: int = Field(..., description="Number of pages in the PDF")
    chunks_count: int = Field(
        ..., description="Number of chunks created from extracted text (Phase 3)"
    )
    upload_timestamp: datetime = Field(
        ..., description="Timestamp when the file was uploaded"
    )
    status: str = Field(default="success", description="Upload status")
    message: str = Field(default="File uploaded and processed successfully")


class ChunkResponse(BaseModel):
    """Response model for chunk retrieval endpoints."""

    doc_id: str = Field(..., description="Document ID")
    chunks: list = Field(..., description="List of text chunks")
    chunk_count: int = Field(..., description="Total number of chunks")


class ChunkStatistics(BaseModel):
    """Response model for chunk statistics."""

    doc_id: str = Field(..., description="Document ID")
    total_chunks: int = Field(..., description="Number of chunks")
    total_characters: int = Field(..., description="Total characters in all chunks")
    average_chunk_size: int = Field(..., description="Average chunk size")
    min_chunk_size: int = Field(..., description="Minimum chunk size")
    max_chunk_size: int = Field(..., description="Maximum chunk size")


class ErrorResponse(BaseModel):
    """Response model for error scenarios."""

    status: str = Field(default="error")
    message: str = Field(..., description="Error message")
    detail: Optional[str] = Field(None, description="Detailed error information")


class QueryRequest(BaseModel):
    """Request model for RAG query endpoint."""

    question: str = Field(..., description="User's question or query", min_length=1)
    doc_id: Optional[str] = Field(
        None, description="Optional document ID to filter results"
    )
    top_k: int = Field(
        default=3,
        ge=1,
        le=5,
        description="Number of chunks to retrieve (1-5)",
    )
    use_ai: bool = Field(
        default=True,
        description="Whether to generate answer with AI (set False for context-only)",
    )


class RetrievedChunk(BaseModel):
    """Model for a retrieved chunk in query response."""

    rank: int = Field(..., description="Rank in results (1-based)")
    content: str = Field(..., description="Full chunk text")
    similarity_score: float = Field(
        ..., description="Similarity score (0-1, 1=most similar)"
    )
    document_id: str = Field(..., description="Document ID")
    chunk_index: int = Field(..., description="Chunk index in document")


class QueryResponse(BaseModel):
    """Response model for RAG query endpoint."""

    question: str = Field(..., description="The user's question")
    answer: str = Field(
        ..., description="Generated answer or context summary"
    )
    context_used: int = Field(
        default=0, description="Number of source chunks used"
    )
    sources: list = Field(
        default_factory=list, description="Retrieved sources/chunks used"
    )
    processing_time_ms: int = Field(
        default=0, description="Time taken to process the query in milliseconds"
    )
    status: str = Field(
        default="success", description="Status of the query (success, no_context, error)"
    )
    from_cache: bool = Field(
        default=False, description="Phase 10: Whether response came from cache (faster response)"
    )
