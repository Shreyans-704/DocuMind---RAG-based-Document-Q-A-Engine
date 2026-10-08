"""
Authentication dependencies and utilities (Phase 9).

Provides FastAPI dependencies for route protection.
"""

import logging
from typing import Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.auth_service import verify_token, get_user_by_id
from app.models.database import User

logger = logging.getLogger(__name__)

# HTTP Bearer scheme for extracting token from Authorization header
# auto_error=False allows optional authentication (returns None if no credentials)
security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials = Depends(security),
    db: Session = Depends(get_db),
) -> User:
    """
    FastAPI dependency to get the current authenticated user.
    
    Usage:
        @router.post("/protected")
        async def protected_route(user: User = Depends(get_current_user)):
            ...
    
    Args:
        credentials: HTTP Bearer token from Authorization header
        db: Database session
        
    Returns:
        User instance
        
    Raises:
        HTTPException: If token is invalid or user not found
    """
    if not credentials:
        logger.warning("[AUTH] No credentials provided")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = credentials.credentials
    
    # Verify token
    payload = verify_token(token)
    if not payload:
        logger.warning("[AUTH] Invalid or expired token provided")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Get user ID from token
    user_id: Optional[int] = payload.get("sub")
    if not user_id:
        logger.warning("[AUTH] Token missing user_id")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Convert string user_id to int
    try:
        user_id = int(user_id)
    except (ValueError, TypeError):
        logger.warning(f"[AUTH] Invalid user_id in token: {user_id}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Get user from database
    user = await get_user_by_id(db, user_id)
    if not user:
        logger.warning(f"[AUTH] User not found: {user_id}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not user.is_active:
        logger.warning(f"[AUTH] User account inactive: {user_id}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    return user


async def get_current_user_optional(
    credentials: Optional = Depends(security),
    db: Session = Depends(get_db),
) -> Optional[User]:
    """
    Optional authentication dependency.
    
    Returns the current user if authenticated, None otherwise.
    
    Usage:
        @router.get("/public")
        async def public_route(user: Optional[User] = Depends(get_current_user_optional)):
            if user:
                # User is authenticated
            else:
                # User is not authenticated
    
    Args:
        credentials: Optional HTTP Bearer token
        db: Database session
        
    Returns:
        User instance or None
    """
    if not credentials:
        return None
    
    token = credentials.credentials
    payload = verify_token(token)
    
    if not payload:
        return None
    
    user_id: Optional[int] = payload.get("sub")
    if not user_id:
        return None
    
    try:
        user_id = int(user_id)
    except (ValueError, TypeError):
        return None
    
    user = await get_user_by_id(db, user_id)
    return user if user and user.is_active else None
