"""
Database service for document operations (Phase 8).

Handles persistence of document metadata and status tracking.
"""

import logging
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import desc
from app.models.database import Document
from datetime import datetime

logger = logging.getLogger(__name__)


def create_document(
    db: Session,
    user_id: int,
    doc_id: str,
    filename: str,
    file_size: int,
    pages_count: int,
    chunks_count: int,
    text_length: int,
    text_preview: str = "",
    extracted_text: str = "",
) -> Document:
    """
    Create and save document metadata to database.
    
    Args:
        db: Database session
        user_id: Owner user ID
        doc_id: Unique document identifier
        filename: Original filename
        file_size: File size in bytes
        pages_count: Number of pages
        chunks_count: Number of text chunks
        text_length: Total extracted text length
        text_preview: Preview of extracted text
        extracted_text: Full extracted text (truncated to 5000 chars)
        
    Returns:
        Created Document instance
        
    Raises:
        Exception: If document creation fails
    """
    try:
        logger.info(f"[DB] Creating document record: {doc_id} ({filename})")
        
        # Truncate extracted text to first 5000 chars for storage
        stored_text = extracted_text[:5000] if extracted_text else ""
        
        document = Document(
            doc_id=doc_id,
            user_id=user_id,
            filename=filename,
            file_size=file_size,
            pages_count=pages_count,
            chunks_count=chunks_count,
            text_length=text_length,
            extracted_text=stored_text,
            text_preview=text_preview,
            embedding_status="pending",
            upload_timestamp=datetime.utcnow(),
        )
        
        db.add(document)
        db.commit()
        db.refresh(document)
        
        logger.info(f"[DB] Document created successfully: {doc_id} (DB ID: {document.id})")
        return document
        
    except Exception as e:
        db.rollback()
        logger.error(f"[DB] Failed to create document: {str(e)}", exc_info=True)
        raise


def update_document_status(
    db: Session,
    doc_id: str,
    status: str,
    vector_store_id: Optional[str] = None,
    error_message: Optional[str] = None,
) -> Optional[Document]:
    """
    Update document embedding status.
    
    Args:
        db: Database session
        doc_id: Document identifier
        status: New status (pending, processing, completed, error)
        vector_store_id: Optional ChromaDB collection ID
        error_message: Error details if status is error
        
    Returns:
        Updated Document instance or None if not found
    """
    try:
        logger.info(f"[DB] Updating document status: {doc_id} → {status}")
        
        document = db.query(Document).filter(Document.doc_id == doc_id).first()
        
        if not document:
            logger.warning(f"[DB] Document not found: {doc_id}")
            return None
        
        document.embedding_status = status
        document.error_message = error_message  # Store error details
        
        if status == "completed":
            document.processing_completed_at = datetime.utcnow()
            document.error_message = None  # Clear error on success
            if vector_store_id:
                document.vector_store_id = vector_store_id
        
        db.commit()
        db.refresh(document)
        
        logger.info(f"[DB] Document status updated: {doc_id} → {status}")
        return document
        
    except Exception as e:
        db.rollback()
        logger.error(f"[DB] Failed to update document status: {str(e)}", exc_info=True)
        raise


def get_document_by_id(
    db: Session,
    doc_id: str,
) -> Optional[Document]:
    """
    Retrieve document by doc_id.
    
    Args:
        db: Database session
        doc_id: Document identifier
        
    Returns:
        Document instance or None if not found
    """
    try:
        document = db.query(Document).filter(Document.doc_id == doc_id).first()
        if document:
            logger.info(f"[DB] Retrieved document: {doc_id}")
        else:
            logger.warning(f"[DB] Document not found: {doc_id}")
        return document
        
    except Exception as e:
        logger.error(f"[DB] Failed to retrieve document: {str(e)}", exc_info=True)
        raise


def get_user_documents(
    db: Session,
    user_id: int,
    limit: int = 100,
) -> list[Document]:
    """
    Get all documents for a user.
    
    Args:
        db: Database session
        user_id: User ID
        limit: Maximum number of documents to return
        
    Returns:
        List of Document instances
    """
    try:
        documents = (
            db.query(Document)
            .filter(Document.user_id == user_id)
            .order_by(desc(Document.upload_timestamp))
            .limit(limit)
            .all()
        )
        
        logger.info(f"[DB] Retrieved {len(documents)} documents for user {user_id}")
        return documents
        
    except Exception as e:
        logger.error(f"[DB] Failed to retrieve user documents: {str(e)}", exc_info=True)
        raise


def delete_document(
    db: Session,
    doc_id: str,
) -> bool:
    """
    Delete a document and related data.
    
    Args:
        db: Database session
        doc_id: Document identifier
        
    Returns:
        True if deleted, False if not found
    """
    try:
        document = db.query(Document).filter(Document.doc_id == doc_id).first()
        
        if not document:
            logger.warning(f"[DB] Document not found for deletion: {doc_id}")
            return False
        
        logger.info(f"[DB] Deleting document: {doc_id}")
        db.delete(document)
        db.commit()
        
        logger.info(f"[DB] Document deleted: {doc_id}")
        return True
        
    except Exception as e:
        db.rollback()
        logger.error(f"[DB] Failed to delete document: {str(e)}", exc_info=True)
        raise
