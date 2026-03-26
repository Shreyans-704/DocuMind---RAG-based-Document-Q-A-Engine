"""
Admin endpoints for database management and analytics (Phase 8).

Provides administrative operations for database inspection and statistics.
"""

import logging
from fastapi import APIRouter, HTTPException, status, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.core.database import get_db
from app.models.database import User, Document, Chat
from app.services.chat_db_service import get_chat_analytics

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/stats/overview")
async def get_database_overview(db: Session = Depends(get_db)) -> dict:
    """
    Get overall database statistics.
    
    Returns:
        Dictionary with database statistics including:
        - total_users: Number of registered users
        - total_documents: Total documents uploaded
        - total_chats: Total chat queries
        - avg_document_chats: Average queries per document
    
    Raises:
        HTTPException: If query fails
    """
    try:
        logger.info("[ADMIN] Fetching database overview statistics")
        
        total_users = db.query(func.count(User.id)).scalar()
        total_documents = db.query(func.count(Document.id)).scalar()
        total_chats = db.query(func.count(Chat.id)).scalar()
        
        # Calculate average chats per document
        avg_chats = db.query(func.avg(func.count(Chat.id))).select_from(Chat).group_by(Chat.doc_id).scalar() if total_documents > 0 else 0
        
        # Calculate average document size
        avg_doc_size = db.query(func.avg(Document.file_size)).scalar()
        
        stats = {
            "total_users": total_users or 0,
            "total_documents": total_documents or 0,
            "total_chats": total_chats or 0,
            "avg_chats_per_document": float(avg_chats or 0),
            "avg_document_size_bytes": int(avg_doc_size or 0),
        }
        
        logger.info(f"[ADMIN] Overview stats: {stats}")
        return stats
        
    except Exception as e:
        logger.error(f"[ADMIN] Failed to fetch overview: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch database statistics",
        ) from e


@router.get("/users")
async def list_users(
    limit: int = 100,
    skip: int = 0,
    db: Session = Depends(get_db),
) -> dict:
    """
    List all registered users.
    
    Args:
        limit: Maximum number of users to return
        skip: Number of users to skip (pagination)
        db: Database session
        
    Returns:
        Dictionary with users list and metadata
    """
    try:
        logger.info(f"[ADMIN] Listing users (limit={limit}, skip={skip})")
        
        total = db.query(func.count(User.id)).scalar()
        users = db.query(User).offset(skip).limit(limit).all()
        
        users_data = [
            {
                "id": u.id,
                "username": u.username,
                "email": u.email,
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat(),
                "document_count": len(u.documents),
                "chat_count": len(u.chats),
            }
            for u in users
        ]
        
        logger.info(f"[ADMIN] Retrieved {len(users_data)} users (total: {total})")
        return {
            "total": total,
            "skip": skip,
            "limit": limit,
            "users": users_data,
        }
        
    except Exception as e:
        logger.error(f"[ADMIN] Failed to list users: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list users",
        ) from e


@router.get("/documents")
async def list_documents(
    user_id: int = None,
    limit: int = 100,
    skip: int = 0,
    db: Session = Depends(get_db),
) -> dict:
    """
    List all documents, optionally filtered by user.
    
    Args:
        user_id: Optional user ID to filter documents
        limit: Maximum number of documents to return
        skip: Number of documents to skip (pagination)
        db: Database session
        
    Returns:
        Dictionary with documents list and metadata
    """
    try:
        logger.info(f"[ADMIN] Listing documents (user_id={user_id}, limit={limit})")
        
        query = db.query(Document)
        
        if user_id:
            query = query.filter(Document.user_id == user_id)
        
        total = query.count()
        documents = query.offset(skip).limit(limit).all()
        
        docs_data = [
            {
                "id": d.id,
                "doc_id": d.doc_id,
                "filename": d.filename,
                "user_id": d.user_id,
                "file_size": d.file_size,
                "pages_count": d.pages_count,
                "chunks_count": d.chunks_count,
                "embedding_status": d.embedding_status,
                "upload_timestamp": d.upload_timestamp.isoformat(),
                "chat_count": len(d.chats),
            }
            for d in documents
        ]
        
        logger.info(f"[ADMIN] Retrieved {len(docs_data)} documents (total: {total})")
        return {
            "total": total,
            "skip": skip,
            "limit": limit,
            "documents": docs_data,
        }
        
    except Exception as e:
        logger.error(f"[ADMIN] Failed to list documents: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list documents",
        ) from e


@router.get("/documents/{doc_id}/stats")
async def get_document_stats(
    doc_id: int,
    db: Session = Depends(get_db),
) -> dict:
    """
    Get detailed statistics for a specific document.
    
    Args:
        doc_id: Document database ID
        db: Database session
        
    Returns:
        Dictionary with document statistics
        
    Raises:
        HTTPException: If document not found
    """
    try:
        logger.info(f"[ADMIN] Fetching stats for document {doc_id}")
        
        document = db.query(Document).filter(Document.id == doc_id).first()
        
        if not document:
            logger.warning(f"[ADMIN] Document not found: {doc_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document with ID {doc_id} not found",
            )
        
        # Get chat analytics
        analytics = await get_chat_analytics(db, doc_id)
        
        stats = {
            "document_id": document.id,
            "doc_id": document.doc_id,
            "filename": document.filename,
            "file_size": document.file_size,
            "pages_count": document.pages_count,
            "chunks_count": document.chunks_count,
            "text_length": document.text_length,
            "embedding_status": document.embedding_status,
            "upload_timestamp": document.upload_timestamp.isoformat(),
            "processing_completed_at": document.processing_completed_at.isoformat() if document.processing_completed_at else None,
            "analytics": analytics,
        }
        
        logger.info(f"[ADMIN] Document stats retrieved: {document.doc_id}")
        return stats
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[ADMIN] Failed to get document stats: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get document statistics",
        ) from e


@router.get("/documents/{doc_id}/chats")
async def get_document_chat_history(
    doc_id: int,
    limit: int = 50,
    skip: int = 0,
    db: Session = Depends(get_db),
) -> dict:
    """
    Get chat history for a specific document.
    
    Args:
        doc_id: Document database ID
        limit: Maximum number of chats to return
        skip: Number of chats to skip (pagination)
        db: Database session
        
    Returns:
        Dictionary with chat history
        
    Raises:
        HTTPException: If document not found
    """
    try:
        logger.info(f"[ADMIN] Fetching chat history for document {doc_id}")
        
        document = db.query(Document).filter(Document.id == doc_id).first()
        
        if not document:
            logger.warning(f"[ADMIN] Document not found: {doc_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document with ID {doc_id} not found",
            )
        
        total = db.query(func.count(Chat.id)).filter(Chat.doc_id == doc_id).scalar()
        chats = (
            db.query(Chat)
            .filter(Chat.doc_id == doc_id)
            .offset(skip)
            .limit(limit)
            .all()
        )
        
        chats_data = [
            {
                "id": c.id,
                "question": c.question,
                "answer": c.answer[:100] + "..." if len(c.answer) > 100 else c.answer,
                "retrieved_chunks_count": c.retrieved_chunks_count,
                "top_source_confidence": c.top_source_confidence,
                "processing_time_ms": c.processing_time_ms,
                "is_helpful": c.is_helpful,
                "query_timestamp": c.query_timestamp.isoformat(),
            }
            for c in chats
        ]
        
        logger.info(f"[ADMIN] Retrieved {len(chats_data)} chats (total: {total})")
        return {
            "document_id": doc_id,
            "total": total,
            "skip": skip,
            "limit": limit,
            "chats": chats_data,
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[ADMIN] Failed to get chat history: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get chat history",
        ) from e


@router.get("/embedding-status")
async def get_embedding_status(db: Session = Depends(get_db)) -> dict:
    """
    Get embedding status statistics across all documents.
    
    Returns:
        Dictionary with embedding status breakdown
    """
    try:
        logger.info("[ADMIN] Fetching embedding status statistics")
        
        statuses = db.query(
            Document.embedding_status,
            func.count(Document.id).label("count"),
        ).group_by(Document.embedding_status).all()
        
        status_breakdown = {
            status: count
            for status, count in statuses
        }
        
        # Ensure all statuses are represented
        for status in ["pending", "processing", "completed", "error"]:
            if status not in status_breakdown:
                status_breakdown[status] = 0
        
        logger.info(f"[ADMIN] Embedding status: {status_breakdown}")
        return status_breakdown
        
    except Exception as e:
        logger.error(f"[ADMIN] Failed to get embedding status: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get embedding status",
        ) from e


@router.delete("/documents/{doc_id}")
async def delete_document_admin(
    doc_id: int,
    db: Session = Depends(get_db),
) -> dict:
    """
    Delete a document and all related chat history (admin operation).
    
    Args:
        doc_id: Document database ID
        db: Database session
        
    Returns:
        Dictionary with deletion status
        
    Raises:
        HTTPException: If document not found
    """
    try:
        logger.info(f"[ADMIN] Deleting document {doc_id}")
        
        document = db.query(Document).filter(Document.id == doc_id).first()
        
        if not document:
            logger.warning(f"[ADMIN] Document not found: {doc_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document with ID {doc_id} not found",
            )
        
        # Get related chat count
        chat_count = db.query(func.count(Chat.id)).filter(Chat.doc_id == doc_id).scalar()
        
        # Delete document (cascades to chats)
        db.delete(document)
        db.commit()
        
        logger.info(f"[ADMIN] Document deleted: {document.doc_id} (cascaded {chat_count} chats)")
        return {
            "deleted": True,
            "document_id": doc_id,
            "doc_id_str": document.doc_id,
            "cascaded_chats": chat_count,
        }
        
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"[ADMIN] Failed to delete document: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete document",
        ) from e
