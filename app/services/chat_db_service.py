"""
Database service for chat operations (Phase 8).

Handles persistence of query history and analytics.
"""

import logging
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import desc
from app.models.database import Chat
from datetime import datetime

logger = logging.getLogger(__name__)


async def create_chat(
    db: Session,
    user_id: int,
    doc_id: int,
    question: str,
    answer: str,
    retrieved_chunks_count: int = 0,
    top_source_confidence: float = 0.0,
    processing_time_ms: int = 0,
) -> Chat:
    """
    Save a chat query and response to database.
    
    Args:
        db: Database session
        user_id: User who made the query
        doc_id: Document database ID (not doc_id string)
        question: User's question
        answer: Generated answer
        retrieved_chunks_count: Number of chunks retrieved
        top_source_confidence: Confidence of top source (0-1)
        processing_time_ms: Processing time in milliseconds
        
    Returns:
        Created Chat instance
        
    Raises:
        Exception: If chat creation fails
    """
    try:
        logger.info(f"[DB] Creating chat record for user {user_id} on document {doc_id}")
        
        chat = Chat(
            user_id=user_id,
            doc_id=doc_id,
            question=question,
            answer=answer,
            retrieved_chunks_count=retrieved_chunks_count,
            top_source_confidence=top_source_confidence,
            processing_time_ms=processing_time_ms,
            query_timestamp=datetime.utcnow(),
        )
        
        db.add(chat)
        db.commit()
        db.refresh(chat)
        
        logger.info(f"[DB] Chat created successfully (ID: {chat.id})")
        return chat
        
    except Exception as e:
        db.rollback()
        logger.error(f"[DB] Failed to create chat: {str(e)}", exc_info=True)
        raise


async def update_chat_feedback(
    db: Session,
    chat_id: int,
    is_helpful: bool,
) -> Optional[Chat]:
    """
    Update user feedback for a chat query.
    
    Args:
        db: Database session
        chat_id: Chat record ID
        is_helpful: Whether user found the answer helpful
        
    Returns:
        Updated Chat instance or None if not found
    """
    try:
        logger.info(f"[DB] Updating chat feedback: {chat_id} → helpful={is_helpful}")
        
        chat = db.query(Chat).filter(Chat.id == chat_id).first()
        
        if not chat:
            logger.warning(f"[DB] Chat not found: {chat_id}")
            return None
        
        chat.is_helpful = is_helpful
        db.commit()
        db.refresh(chat)
        
        logger.info(f"[DB] Chat feedback updated: {chat_id}")
        return chat
        
    except Exception as e:
        db.rollback()
        logger.error(f"[DB] Failed to update chat feedback: {str(e)}", exc_info=True)
        raise


async def get_chat_by_id(
    db: Session,
    chat_id: int,
) -> Optional[Chat]:
    """
    Retrieve a chat record by ID.
    
    Args:
        db: Database session
        chat_id: Chat record ID
        
    Returns:
        Chat instance or None if not found
    """
    try:
        chat = db.query(Chat).filter(Chat.id == chat_id).first()
        if chat:
            logger.info(f"[DB] Retrieved chat: {chat_id}")
        else:
            logger.warning(f"[DB] Chat not found: {chat_id}")
        return chat
        
    except Exception as e:
        logger.error(f"[DB] Failed to retrieve chat: {str(e)}", exc_info=True)
        raise


async def get_document_chats(
    db: Session,
    doc_id: int,
    limit: int = 100,
) -> list[Chat]:
    """
    Get all chat queries for a document.
    
    Args:
        db: Database session
        doc_id: Document database ID
        limit: Maximum number of chats to return
        
    Returns:
        List of Chat instances
    """
    try:
        chats = (
            db.query(Chat)
            .filter(Chat.doc_id == doc_id)
            .order_by(desc(Chat.query_timestamp))
            .limit(limit)
            .all()
        )
        
        logger.info(f"[DB] Retrieved {len(chats)} chats for document {doc_id}")
        return chats
        
    except Exception as e:
        logger.error(f"[DB] Failed to retrieve document chats: {str(e)}", exc_info=True)
        raise


async def get_user_chats(
    db: Session,
    user_id: int,
    limit: int = 100,
) -> list[Chat]:
    """
    Get all chat queries for a user across all documents.
    
    Args:
        db: Database session
        user_id: User ID
        limit: Maximum number of chats to return
        
    Returns:
        List of Chat instances
    """
    try:
        chats = (
            db.query(Chat)
            .filter(Chat.user_id == user_id)
            .order_by(desc(Chat.query_timestamp))
            .limit(limit)
            .all()
        )
        
        logger.info(f"[DB] Retrieved {len(chats)} chats for user {user_id}")
        return chats
        
    except Exception as e:
        logger.error(f"[DB] Failed to retrieve user chats: {str(e)}", exc_info=True)
        raise


async def get_chat_analytics(
    db: Session,
    doc_id: int,
) -> dict:
    """
    Get analytics for document queries.
    
    Args:
        db: Database session
        doc_id: Document database ID
        
    Returns:
        Dictionary with analytics metrics
    """
    try:
        chats = db.query(Chat).filter(Chat.doc_id == doc_id).all()
        
        if not chats:
            return {
                "total_queries": 0,
                "avg_confidence": 0.0,
                "avg_retrieval_count": 0,
                "avg_processing_time_ms": 0,
                "helpful_count": 0,
                "helpful_percentage": 0.0,
            }
        
        total = len(chats)
        helpful = sum(1 for c in chats if c.is_helpful is True)
        
        analytics = {
            "total_queries": total,
            "avg_confidence": sum(c.top_source_confidence for c in chats) / total,
            "avg_retrieval_count": sum(c.retrieved_chunks_count for c in chats) / total,
            "avg_processing_time_ms": sum(c.processing_time_ms for c in chats) / total,
            "helpful_count": helpful,
            "helpful_percentage": (helpful / total * 100) if total > 0 else 0.0,
        }
        
        logger.info(f"[DB] Analytics for document {doc_id}: {total} queries, {analytics['helpful_percentage']:.1f}% helpful")
        return analytics
        
    except Exception as e:
        logger.error(f"[DB] Failed to get chat analytics: {str(e)}", exc_info=True)
        raise


async def delete_chat(
    db: Session,
    chat_id: int,
) -> bool:
    """
    Delete a chat record.
    
    Args:
        db: Database session
        chat_id: Chat record ID
        
    Returns:
        True if deleted, False if not found
    """
    try:
        chat = db.query(Chat).filter(Chat.id == chat_id).first()
        
        if not chat:
            logger.warning(f"[DB] Chat not found for deletion: {chat_id}")
            return False
        
        logger.info(f"[DB] Deleting chat: {chat_id}")
        db.delete(chat)
        db.commit()
        
        logger.info(f"[DB] Chat deleted: {chat_id}")
        return True
        
    except Exception as e:
        db.rollback()
        logger.error(f"[DB] Failed to delete chat: {str(e)}", exc_info=True)
        raise
