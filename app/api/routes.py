"""
API routes for DocuMind application.
Includes health checks and general system endpoints.
"""

from fastapi import APIRouter, HTTPException
from datetime import datetime

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", tags=["health"])
async def health_check() -> dict:
    """
    Health check endpoint.
    Returns the current status of the application and timestamp.

    Returns:
        dict: Status information including status, timestamp, and API version.
    """
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "service": "DocuMind Backend",
        "version": "0.1.0",
    }


@router.get("/", tags=["root"])
async def root() -> dict:
    """
    Root endpoint providing basic API information.

    Returns:
        dict: API metadata and available endpoints documentation.
    """
    return {
        "name": "DocuMind API",
        "version": "0.1.0",
        "description": "RAG-based Document Q&A Engine",
        "documentation": "/docs",
        "endpoints": {
            "health": "/api/health",
            "docs": "/docs",
            "redoc": "/redoc",
        },
    }
