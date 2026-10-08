"""
Authentication service for Phase 9.

Handles JWT token generation/validation and password hashing.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.database import User

logger = logging.getLogger(__name__)

# Password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    """
    Hash a password using bcrypt.
    
    Args:
        password: Plain text password
        
    Returns:
        Hashed password
    """
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify a password against its hash.
    
    Args:
        plain_password: Plain text password
        hashed_password: Hashed password to compare against
        
    Returns:
        True if password matches, False otherwise
    """
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Create a JWT access token.
    
    Args:
        data: Data to encode in token (typically user_id)
        expires_delta: Optional custom expiration time
        
    Returns:
        JWT token string
    """
    settings = get_settings()
    to_encode = data.copy()
    
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(hours=settings.jwt_expiration_hours)
    
    to_encode.update({"exp": expire})
    
    encoded_jwt = jwt.encode(
        to_encode,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    
    logger.info(f"[AUTH] Access token created for user {data.get('sub')}")
    return encoded_jwt


def create_refresh_token(
    data: dict,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Create a JWT refresh token.
    
    Args:
        data: Data to encode in token
        expires_delta: Optional custom expiration time
        
    Returns:
        JWT refresh token string
    """
    settings = get_settings()
    to_encode = data.copy()
    
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(days=settings.jwt_refresh_expiration_days)
    
    to_encode.update({"exp": expire, "type": "refresh"})
    
    encoded_jwt = jwt.encode(
        to_encode,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    
    logger.info(f"[AUTH] Refresh token created for user {data.get('sub')}")
    return encoded_jwt


def verify_token(token: str) -> Optional[dict]:
    """
    Verify and decode a JWT token.
    
    Args:
        token: JWT token string
        
    Returns:
        Decoded token payload or None if invalid
    """
    settings = get_settings()
    
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
        user_id: str = payload.get("sub")
        
        if user_id is None:
            logger.warning("[AUTH] Token missing 'sub' claim")
            return None
        
        return payload
        
    except JWTError as e:
        logger.warning(f"[AUTH] Invalid token: {str(e)}")
        return None


async def register_user(
    db: Session,
    username: str,
    email: str,
    password: str,
) -> Optional[User]:
    """
    Register a new user.
    
    Args:
        db: Database session
        username: Username
        email: Email address
        password: Plain text password
        
    Returns:
        Created User instance or None if user exists
        
    Raises:
        ValueError: If username or email already exists
    """
    try:
        # Check if username exists
        existing_user = db.query(User).filter(User.username == username).first()
        if existing_user:
            logger.warning(f"[AUTH] Username already exists: {username}")
            raise ValueError(f"Username '{username}' already exists")
        
        # Check if email exists
        existing_email = db.query(User).filter(User.email == email).first()
        if existing_email:
            logger.warning(f"[AUTH] Email already exists: {email}")
            raise ValueError(f"Email '{email}' already exists")
        
        # Create user
        hashed_password = hash_password(password)
        user = User(
            username=username,
            email=email,
            hashed_password=hashed_password,
            is_active=True,
        )
        
        db.add(user)
        db.commit()
        db.refresh(user)
        
        logger.info(f"[AUTH] User registered: {username} (ID: {user.id})")
        return user
        
    except ValueError as e:
        logger.warning(f"[AUTH] Registration failed: {str(e)}")
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"[AUTH] Failed to register user: {str(e)}", exc_info=True)
        raise


async def authenticate_user(
    db: Session,
    username: str,
    password: str,
) -> Optional[User]:
    """
    Authenticate a user by username or email + password.

    The login identifier matches either field so the frontend (which sends
    the email address as `username`) and username-based clients both work.

    Args:
        db: Database session
        username: Username or email address
        password: Plain text password

    Returns:
        User instance if authentication successful, None otherwise
    """
    try:
        user = db.query(User).filter(
            (User.username == username) | (User.email == username)
        ).first()
        
        if not user:
            logger.warning(f"[AUTH] User not found: {username}")
            return None
        
        if not user.is_active:
            logger.warning(f"[AUTH] User account inactive: {username}")
            return None
        
        if not verify_password(password, user.hashed_password):
            logger.warning(f"[AUTH] Invalid password for user: {username}")
            return None
        
        logger.info(f"[AUTH] User authenticated: {username} (ID: {user.id})")
        return user
        
    except Exception as e:
        logger.error(f"[AUTH] Authentication error: {str(e)}", exc_info=True)
        return None


async def get_user_by_id(
    db: Session,
    user_id: int,
) -> Optional[User]:
    """
    Retrieve user by ID.
    
    Args:
        db: Database session
        user_id: User ID
        
    Returns:
        User instance or None if not found
    """
    try:
        user = db.query(User).filter(User.id == user_id).first()
        
        if not user:
            logger.warning(f"[AUTH] User not found: ID {user_id}")
            return None
        
        return user
        
    except Exception as e:
        logger.error(f"[AUTH] Failed to get user: {str(e)}", exc_info=True)
        return None
