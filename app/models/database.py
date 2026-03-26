"""
SQLAlchemy database models for DocuMind (Phase 8).

Provides persistent storage for:
- Users (document owners)
- Documents (uploaded files with metadata)
- Chat history (user questions and AI responses)
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, Float, ForeignKey, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship

Base = declarative_base()


class User(Base):
    """User account model."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    email = Column(String(100), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_active = Column(Boolean, default=True, index=True)

    # Relationships
    documents = relationship("Document", back_populates="owner", cascade="all, delete-orphan")
    chats = relationship("Chat", back_populates="user", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<User(id={self.id}, username={self.username}, email={self.email})>"


class Document(Base):
    """Document metadata model (Phase 2+)."""

    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    doc_id = Column(String(100), unique=True, index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=True)
    filename = Column(String(255), nullable=False)
    file_size = Column(Integer, nullable=False)  # bytes
    pages_count = Column(Integer, nullable=False)
    chunks_count = Column(Integer, nullable=False)
    text_length = Column(Integer, nullable=False)  # extracted text length in chars
    extracted_text = Column(Text, nullable=True)  # Store first 5000 chars for preview
    text_preview = Column(String(500), nullable=True)
    embedding_status = Column(String(50), default="pending", index=True)  # pending, processing, completed, error
    vector_store_id = Column(String(100), nullable=True, index=True)  # ChromaDB collection ref
    upload_timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    processing_completed_at = Column(DateTime, nullable=True)
    error_message = Column(String(500), nullable=True)  # Error details if processing failed
    metadata_json = Column(Text, nullable=True)  # Store additional metadata as JSON

    # Relationships
    owner = relationship("User", back_populates="documents")
    chats = relationship("Chat", back_populates="document", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Document(doc_id={self.doc_id}, filename={self.filename}, status={self.embedding_status})>"


class Chat(Base):
    """Chat history model (Phase 5+)."""

    __tablename__ = "chats"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    doc_id = Column(Integer, ForeignKey("documents.id"), index=True, nullable=True)
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    retrieved_chunks_count = Column(Integer, nullable=False)
    top_source_confidence = Column(Float, nullable=True)  # 0-1 score
    processing_time_ms = Column(Integer, nullable=True)  # Time taken for query
    query_timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    is_helpful = Column(Boolean, nullable=True)  # User feedback

    # Relationships
    user = relationship("User", back_populates="chats")
    document = relationship("Document", back_populates="chats")

    def __repr__(self):
        return f"<Chat(id={self.id}, user_id={self.user_id}, doc_id={self.doc_id})>"
