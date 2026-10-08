"""
Authentication routes for Phase 9.

Provides user registration and login endpoints.
"""

import logging
from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.auth_service import (
    register_user,
    authenticate_user,
    create_access_token,
    create_refresh_token,
)
from app.models.database import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])


# ============================================================================
# Pydantic Request/Response Models
# ============================================================================

class UserRegisterRequest(BaseModel):
    """User registration request."""
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=100)
    
    class Config:
        examples = [{
            "username": "john_doe",
            "email": "john@example.com",
            "password": "SecurePassword123!"
        }]


class UserLoginRequest(BaseModel):
    """User login request."""
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=1, max_length=100)
    
    class Config:
        examples = [{
            "username": "john_doe",
            "password": "SecurePassword123!"
        }]


class TokenResponse(BaseModel):
    """Authentication token response."""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_id: int
    username: str
    email: str
    
    class Config:
        examples = [{
            "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
            "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
            "token_type": "bearer",
            "user_id": 1,
            "username": "john_doe",
            "email": "john@example.com"
        }]


class UserResponse(BaseModel):
    """User response (without sensitive fields)."""
    id: int
    username: str
    email: str
    is_active: bool
    created_at: str
    updated_at: str
    
    class Config:
        from_attributes = True
        examples = [{
            "id": 1,
            "username": "john_doe",
            "email": "john@example.com",
            "is_active": True,
            "created_at": "2024-01-01T00:00:00",
            "updated_at": "2024-01-01T00:00:00"
        }]


class ErrorResponse(BaseModel):
    """Error response."""
    detail: str
    status_code: int


# ============================================================================
# Authentication Endpoints
# ============================================================================

@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse, "description": "Invalid input or user exists"},
        500: {"model": ErrorResponse, "description": "Internal server error"},
    },
)
async def register(
    request: UserRegisterRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    Register a new user and return authentication tokens (Phase 9).
    
    Creates a new user account and returns JWT access and refresh tokens
    that can be used for subsequent authenticated requests.
    
    Args:
        request: Registration request with username, email, password
        db: Database session
        
    Returns:
        TokenResponse with access_token, refresh_token, and user info
        
    Raises:
        HTTPException: If username/email exists or registration fails
    """
    try:
        logger.info(f"[AUTH] Registration attempt: {request.username}")
        
        # Register user
        user = await register_user(
            db=db,
            username=request.username,
            email=request.email,
            password=request.password,
        )
        
        # Create tokens
        access_token = create_access_token({"sub": str(user.id)})
        refresh_token = create_refresh_token({"sub": str(user.id)})
        
        logger.info(f"[AUTH] User registered successfully: {user.username} (ID: {user.id})")
        
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            user_id=user.id,
            username=user.username,
            email=user.email,
        )
        
    except ValueError as e:
        logger.warning(f"[AUTH] Registration validation failed: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e
    except Exception as e:
        logger.error(f"[AUTH] Registration error: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to register user",
        ) from e


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    responses={
        401: {"model": ErrorResponse, "description": "Invalid credentials"},
        500: {"model": ErrorResponse, "description": "Internal server error"},
    },
)
async def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    Authenticate user and return JWT tokens (Phase 9).

    Accepts standard OAuth2 form fields (username + password) to match the
    frontend login form, which sends the email address as `username`.
    The identifier matches username OR email.

    Args:
        form_data: OAuth2 form with username and password
        db: Database session
        
    Returns:
        TokenResponse with access_token, refresh_token, and user info
        
    Raises:
        HTTPException: If credentials are invalid
    """
    try:
        logger.info(f"[AUTH] Login attempt: {form_data.username}")

        # Authenticate user (username or email)
        user = await authenticate_user(
            db=db,
            username=form_data.username,
            password=form_data.password,
        )

        if not user:
            logger.warning(f"[AUTH] Login failed: Invalid credentials for {form_data.username}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password",
            )
        
        # Create tokens
        access_token = create_access_token({"sub": str(user.id)})
        refresh_token = create_refresh_token({"sub": str(user.id)})
        
        logger.info(f"[AUTH] User logged in: {user.username} (ID: {user.id})")
        
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            user_id=user.id,
            username=user.username,
            email=user.email,
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[AUTH] Login error: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process login",
        ) from e


@router.post(
    "/refresh",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    responses={
        401: {"model": ErrorResponse, "description": "Invalid refresh token"},
        500: {"model": ErrorResponse, "description": "Internal server error"},
    },
)
async def refresh_access_token(
    request: dict,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    Refresh access token using refresh token (Phase 9).
    
    Args:
        request: Dictionary with "refresh_token" key
        db: Database session
        
    Returns:
        TokenResponse with new access_token and same refresh_token
        
    Raises:
        HTTPException: If refresh token is invalid
    """
    try:
        refresh_token = request.get("refresh_token")
        
        if not refresh_token:
            logger.warning("[AUTH] Refresh request missing refresh_token")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="refresh_token required",
            )
        
        logger.info("[AUTH] Token refresh attempt")
        
        # Verify refresh token
        from app.services.auth_service import verify_token
        payload = verify_token(refresh_token)
        
        if not payload or payload.get("type") != "refresh":
            logger.warning("[AUTH] Invalid refresh token")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh token",
            )
        
        # Get user ID from token
        user_id_str = payload.get("sub")
        if not user_id_str:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token",
            )
        
        # Get user
        user = await get_user_by_id(db, int(user_id_str))
        if not user:
            logger.warning(f"[AUTH] User not found for token refresh: {user_id_str}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found",
            )
        
        # Create new access token
        new_access_token = create_access_token({"sub": str(user.id)})
        
        logger.info(f"[AUTH] Token refreshed for user: {user.id}")
        
        return TokenResponse(
            access_token=new_access_token,
            refresh_token=refresh_token,
            user_id=user.id,
            username=user.username,
            email=user.email,
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[AUTH] Token refresh error: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to refresh token",
        ) from e


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
async def get_current_user_info(
    user: User = Depends(lambda db: None),  # Placeholder, will import dependency
) -> UserResponse:
    """
    Get current authenticated user information (Phase 9).
    
    Args:
        user: Current authenticated user from dependency
        
    Returns:
        UserResponse with user information
        
    Raises:
        HTTPException: If not authenticated
    """
    from app.core.auth_dependencies import get_current_user
    
    # This is a workaround due to circular imports
    # In practice, FastAPI dependency injection will handle this
    return UserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        is_active=user.is_active,
        created_at=user.created_at.isoformat(),
        updated_at=user.updated_at.isoformat(),
    )
