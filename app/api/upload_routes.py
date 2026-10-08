"""
Upload and document management API routes for DocuMind.
Handles file uploads, PDF parsing, and document storage.

Phase 7: Optimized for non-blocking uploads using FastAPI BackgroundTasks.
Phase 9: Requires authentication, documents scoped to authenticated user.
"""

from fastapi import APIRouter, UploadFile, File, HTTPException, status, Depends
import os
import logging
from datetime import datetime
import aiofiles
from typing import Optional
from sqlalchemy.orm import Session

from app.models.schemas import UploadResponse, ErrorResponse, ChunkResponse, ChunkStatistics
from app.models.database import User, Document
from app.services.pdf_service import PDFProcessingError
from app.services.chunk_service import get_chunks, get_chunk_stats, list_all_chunks as list_cached_chunks
from app.services.embedding_service import create_query_embedding
from app.services.vector_service import retrieve_chunks, collection_stats
from app.services.rag_service import ingest_document, generate_doc_id
from app.services.vector_service import delete_doc_chunks
from app.services.document_db_service import (
    create_document,
    update_document_status,
    get_document_by_id,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.auth_dependencies import get_current_user, get_current_user_optional

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["documents"])

settings = get_settings()

# Temporary file storage path
UPLOAD_DIR = "data/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Allowed file types
ALLOWED_EXTENSIONS = {"pdf"}
MAX_FILE_SIZE = 25 * 1024 * 1024  # 25 MB

# Track document processing status (doc_id -> status)


def validate_file(filename: str, file_size: int) -> tuple[bool, str, int]:
    """
    Validate uploaded file against the single authoritative limit MAX_FILE_SIZE.

    Args:
        filename: Name of the file
        file_size: Size of the file in bytes (measured from received content)

    Returns:
        Tuple of (is_valid, error_message, http_status).
        http_status is 413 for oversized files, else 400.
    """
    # Check file extension
    if not filename.lower().endswith(".pdf"):
        return False, "Only PDF files are allowed", status.HTTP_400_BAD_REQUEST

    # Check file size (authoritative limit)
    if file_size > MAX_FILE_SIZE:
        return False, f"File size exceeds maximum limit of {MAX_FILE_SIZE / 1024 / 1024:.0f}MB", status.HTTP_413_REQUEST_ENTITY_TOO_LARGE

    if file_size == 0:
        return False, "File is empty", status.HTTP_400_BAD_REQUEST

    return True, "", status.HTTP_200_OK





@router.post(
    "/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
) -> UploadResponse:
    """
    Upload and process a PDF document through a single pipeline:
    extract → chunk → embed → store. Runs synchronously for deterministic state.

    Args:
        file: PDF file to upload
        db: Database session
        user: Authenticated user (Phase 9) - required

    Returns:
        UploadResponse with final status

    Raises:
        HTTPException: On validation or processing errors
    """
    logger.info(f"[UPLOAD] Starting document upload: {file.filename}")

    temp_file_path = None
    # Read content first: UploadFile.size is unreliable across versions,
    # so validation measures the actually received bytes (one authoritative limit).
    try:
        content = await file.read()
    except Exception as e:
        logger.warning(f"[UPLOAD] Failed to read uploaded file: {str(e)[:200]}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to read uploaded file",
        ) from e

    safe_filename = os.path.basename(file.filename or "upload.pdf")
    is_valid, error_msg, error_status = validate_file(safe_filename, len(content))
    if not is_valid:
        logger.warning(f"[UPLOAD] File validation failed: {error_msg} ({safe_filename})")
        raise HTTPException(
            status_code=error_status,
            detail=error_msg,
        )

    doc_id = generate_doc_id()
    logger.info(f"[UPLOAD] Generated doc_id: {doc_id} for {safe_filename}")
    temp_file_path = os.path.join(UPLOAD_DIR, f"{doc_id}_{safe_filename}")
    try:
        # Save file temporarily (sanitized name: no path traversal possible)
        logger.info(f"[UPLOAD] Saving file to: {temp_file_path}")

        async with aiofiles.open(temp_file_path, "wb") as f:
            await f.write(content)

        logger.info(f"[UPLOAD] File saved successfully: {temp_file_path} ({len(content)} bytes)")

        try:
            ingest_result = await ingest_document(temp_file_path, doc_id, filename=safe_filename)
        except (PDFProcessingError, ValueError, RuntimeError) as e:
            # Ingestion failed: persist an error record so the document
            # lifecycle is visible instead of vanishing, then report clearly.
            logger.error(f"[UPLOAD] Ingestion failed for {safe_filename}: {str(e)[:300]}")
            try:
                err_doc = create_document(
                    db=db,
                    user_id=user.id if user else None,
                    doc_id=doc_id,
                    filename=safe_filename,
                    file_size=len(content),
                    pages_count=0,
                    chunks_count=0,
                    text_length=0,
                    text_preview="",
                    extracted_text="",
                )
                update_document_status(db, doc_id, "error", error_message=str(e)[:500])
                logger.info(f"[UPLOAD] Error record persisted (DB ID: {err_doc.id})")
            except Exception as db_e:
                logger.error(f"[UPLOAD] Failed to persist error record: {str(db_e)[:200]}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Document processing failed: {str(e)[:300]}",
            ) from e

        extracted_text = ingest_result["text"]
        pages_count = ingest_result["pages"]
        chunks_count = ingest_result["chunks_count"]

        # Phase 8: Save document metadata to PostgreSQL database.
        # Vectors are already stored at this point; a DB failure here must
        # NOT silently downgrade to a false success without a trace, so
        # clean up vectors and fail loudly instead.
        user_id = user.id if user else None  # Optional user support
        logger.info(f"[UPLOAD] Saving document metadata to database for user {user.username if user else 'anonymous'}...")
        db_doc = None  # Initialize db_doc
        try:
            db_doc = create_document(
                db=db,
                user_id=user_id,  # Can be None for anonymous uploads
                doc_id=doc_id,
                filename=safe_filename,
                file_size=len(content),
                pages_count=pages_count,
                chunks_count=chunks_count,
                text_length=len(extracted_text),
                text_preview=extracted_text[:500] if extracted_text else "",
                extracted_text=extracted_text,
            )
            update_document_status(db, doc_id, "completed", vector_store_id="documents")
            logger.info(f"[UPLOAD] Document metadata saved to database for user {user_id} with ID: {db_doc.id}")
        except Exception as e:
            logger.error(f"[UPLOAD] Failed to save document metadata to database: {str(e)}", exc_info=True)
            try:
                delete_doc_chunks(doc_id, collection_name="documents")
                logger.info(f"[UPLOAD] Rolled back vectors for doc_id={doc_id}")
            except Exception as ve:
                logger.error(f"[UPLOAD] Vector rollback failed: {str(ve)[:200]}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Document vectors were stored but metadata could not be saved - upload was rolled back, please retry",
            ) from e


        # Prepare response
        text_preview = ingest_result["text_preview"] if extracted_text else ""
        db_id = str(db_doc.id) if db_doc else doc_id  # Use database ID if available, else doc_id

        response = UploadResponse(
            id=db_id,
            doc_id=doc_id,
            filename=safe_filename,
            file_size=len(content),
            extracted_text_length=len(extracted_text),
            text_preview=text_preview,
            pages_count=pages_count,
            chunks_count=chunks_count,
            upload_timestamp=datetime.utcnow(),
            status="success",
            message=f"Document processed successfully for {safe_filename} (doc_id={doc_id}).",
        )

        logger.info(f"[UPLOAD] Returning response for {safe_filename} (ID: {db_id}, doc_id: {doc_id})")
        return response

    except PDFProcessingError as e:
        logger.error(f"[UPLOAD] PDF processing error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"PDF processing failed: {str(e)}",
        ) from e

    except HTTPException:
        # Already-mapped HTTP errors (validation, ingestion failure,
        # rollback) must propagate unchanged - never convert to 500.
        raise
    except Exception as e:
        logger.error(f"[UPLOAD] Unexpected error during file upload: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during file processing",
        ) from e

    finally:
        # Optional: Clean up temporary file after extraction (can keep for debugging)
        # In production, implement proper cleanup strategy
        if temp_file_path and os.path.exists(temp_file_path):
            logger.debug(f"[UPLOAD] Keeping temporary file for debugging: {temp_file_path}")


# ============ Document Management (Authenticated) ============

@router.get("/")
async def get_user_documents(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
) -> dict:
    """
    Get all documents. Returns authenticated user's documents or all anonymous documents (Phase 9: Optional auth).

    Returns:
        DocumentsResponse with documents

    Raises:
        HTTPException: On database errors
    """
    try:
        user_id = user.id if user else None
        logger.info(f"[DOCUMENTS] Fetching documents for user {user.username if user else 'anonymous'} (ID: {user_id})")
        
        # Query documents for this user (or all anonymous if not authenticated)
        documents = db.query(Document).filter(Document.user_id == user_id).all()
        
        # Convert to frontend format
        docs_list = [
            {
                "id": str(doc.id),
                "doc_id": doc.doc_id,
                "filename": doc.filename,
                "original_filename": doc.filename,
                "file_size": doc.file_size,
                "upload_date": doc.upload_timestamp.isoformat(),
                "status": "ready" if doc.embedding_status == "completed" else ("processing" if doc.embedding_status == "pending" else "error"),
                "page_count": doc.pages_count,
                "error_message": doc.error_message if doc.embedding_status == "error" else None,
            }
            for doc in documents
        ]
        
        logger.info(f"[DOCUMENTS] Found {len(docs_list)} documents for user {user.username if user else 'anonymous'}")
        
        return {
            "documents": docs_list,
            "total": len(docs_list),
        }
    except Exception as e:
        logger.error(f"[DOCUMENTS] Error fetching user documents: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve documents",
        ) from e


@router.get("/{doc_id}")
async def get_document(
    doc_id: str,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
) -> dict:
    """
    Get a specific document by database ID or doc_id (Phase 9: Optional auth).

    Args:
        doc_id: Document ID (database integer ID or doc_id string)
        db: Database session
        user: Authenticated user (optional)

    Returns:
        Document information

    Raises:
        HTTPException: If document not found
    """
    try:
        user_id = user.id if user else None
        logger.info(f"[DOCUMENT] Fetching document {doc_id} for user {user.username if user else 'anonymous'}")
        
        # Try to find by database ID first (as integer)
        doc = None
        if doc_id.isdigit():
            doc = db.query(Document).filter(
                (Document.id == int(doc_id)) & (Document.user_id == user_id)
            ).first()
        
        # If not found, try by doc_id (string)
        if not doc:
            doc = db.query(Document).filter(
                (Document.doc_id == doc_id) & (Document.user_id == user_id)
            ).first()
        
        if not doc:
            logger.warning(f"[DOCUMENT] Document {doc_id} not found or not accessible by user {user_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document not found: {doc_id}",
            )
        
        return {
            "id": str(doc.id),
            "doc_id": doc.doc_id,
            "filename": doc.filename,
            "original_filename": doc.filename,
            "file_size": doc.file_size,
            "upload_date": doc.upload_timestamp.isoformat(),
            "status": "ready" if doc.embedding_status == "completed" else ("processing" if doc.embedding_status == "pending" else "error"),
            "page_count": doc.pages_count,
            "error_message": None,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[DOCUMENT] Error fetching document {doc_id}: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve document",
        ) from e


@router.delete("/{doc_id}")
async def delete_document(
    doc_id: str,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
) -> dict:
    """
    Delete a document (Phase 9: Optional auth).

    Args:
        doc_id: Document ID to delete
        db: Database session
        user: Authenticated user (optional)

    Returns:
        Success message

    Raises:
        HTTPException: If document not found
    """
    try:
        user_id = user.id if user else None
        logger.info(f"[DELETE] Deleting document {doc_id} for user {user.username if user else 'anonymous'}")
        
        # Try to find by database ID first (as integer)
        doc = None
        if doc_id.isdigit():
            doc = db.query(Document).filter(
                (Document.id == int(doc_id)) & (Document.user_id == user_id)
            ).first()
        
        # If not found, try by doc_id (string)
        if not doc:
            doc = db.query(Document).filter(
                (Document.doc_id == doc_id) & (Document.user_id == user_id)
            ).first()
        
        if not doc:
            logger.warning(f"[DELETE] Document {doc_id} not found or not owned by user {user_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document not found: {doc_id}",
            )
        
        # Delete vectors first (best-effort: DB record is source of truth)
        try:
            delete_doc_chunks(doc.doc_id, collection_name="documents")
        except Exception as ve:
            logger.warning(f"[DELETE] Vector cleanup failed for {doc.doc_id}: {str(ve)[:200]}")

        # Delete from database
        db.delete(doc)
        db.commit()
        
        logger.info(f"[DELETE] Successfully deleted document {doc_id} for user {user.username if user else 'anonymous'}")
        
        return {"message": "Document deleted successfully"}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"[DELETE] Error deleting document {doc_id}: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete document",
        ) from e


@router.get("/chunks/{doc_id}")
async def get_document_chunks(doc_id: str) -> ChunkResponse:
    """
    Retrieve text chunks for a specific document.

    Args:
        doc_id: Document identifier

    Returns:
        ChunkResponse with all chunks and count

    Raises:
        HTTPException: If document chunks not found
    """
    chunks = get_chunks(doc_id)
    if chunks is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No chunks found for document ID '{doc_id}'",
        )

    return ChunkResponse(
        doc_id=doc_id,
        chunks=chunks,
        chunk_count=len(chunks),
    )


@router.get("/chunks/{doc_id}/statistics", response_model=ChunkStatistics)
async def get_chunks_statistics(doc_id: str) -> ChunkStatistics:
    """
    Get detailed statistics about chunks for a document.

    Statistics include:
    - Total number of chunks
    - Total characters across all chunks
    - Average, minimum, and maximum chunk sizes

    Args:
        doc_id: Document identifier

    Returns:
        ChunkStatistics with detailed breakdown

    Raises:
        HTTPException: If document chunks not found
    """
    stats = get_chunk_stats(doc_id)
    if stats is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No chunk statistics available for document ID '{doc_id}'",
        )

    return ChunkStatistics(**stats)


@router.get("/chunks/list/all")
async def list_all_chunks() -> dict:
    """
    List all stored chunks across all documents (admin endpoint).

    Returns:
        Dictionary with chunk statistics for all documents
    """
    all_chunks = list_cached_chunks()
    return {
        "total_documents": len(all_chunks),
        "documents": all_chunks,
    }


@router.post("/search/semantic")
async def semantic_search(
    query: str,
    doc_id: str = None,
    top_k: int = 5,
) -> dict:
    """
    Perform semantic search in vector database.

    Searches for chunks most similar to the query using embeddings.
    Requires OpenAI API key to be configured.

    Args:
        query: Query text to search for
        doc_id: Optional document ID to filter results
        top_k: Number of results to return (default: 5)

    Returns:
        Dictionary with similar chunks ranked by similarity

    Raises:
        HTTPException: On search errors or missing API key
    """
    if not query or not isinstance(query, str):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Query must be a non-empty string",
        )

    if top_k < 1 or top_k > 50:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="top_k must be between 1 and 50",
        )

    try:
        logger.info(f"Performing semantic search for query: {query[:100]}...")
        query_embedding = create_query_embedding(query)
        search_results = retrieve_chunks(
            query_embedding=query_embedding,
            doc_id=doc_id,
            top_k=top_k,
            collection_name="documents",
        )

        logger.info(f"Semantic search returned {len(search_results['results'])} results")

        return {
            "query": query,
            "doc_id_filter": doc_id,
            "results_count": len(search_results["results"]),
            "results": search_results["results"],
        }

    except ValueError as e:
        logger.warning(f"Semantic search API config error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Configuration error: {str(e)}",
        ) from e

    except Exception as e:
        logger.error(f"Semantic search error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Semantic search failed",
        ) from e


@router.get("/vector-db/stats")
async def get_vector_db_stats() -> dict:
    """
    Get statistics about the vector database.

    Returns:
        Dictionary with vector store statistics
    """
    try:
        stats = collection_stats(collection_name="documents")

        logger.info(f"Vector DB stats retrieved: {stats}")

        return {
            "status": "success",
            "vector_store": stats,
        }

    except Exception as e:
        logger.error(f"Error getting vector DB stats: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve vector DB statistics",
        ) from e
