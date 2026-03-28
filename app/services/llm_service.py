"""
🚀 Gemini API LLM Service - Cloud-based LLM for DocuMind

📝 Architecture:
- Always uses Google Gemini API for production-ready responses

🔧 Usage:
from app.services.llm_service import generate_answer_sync, stream_answer

✅ Environment Variables:
- GEMINI_API_KEY: Required (set on Render)
"""

import logging

logger = logging.getLogger(__name__)

# Always use Gemini API
from app.services.gemini_service import (
    generate_answer_sync,
    stream_answer,
    check_gemini_connection as check_connection,
)

logger.info("✅ Using Google Gemini API service")


def get_current_mode() -> str:
    """Return current LLM mode"""
    return "cloud"


async def health_check() -> dict:
    """Check health of Gemini API service"""
    is_healthy = check_connection()
    return {
        "healthy": is_healthy,
        "mode": get_current_mode(),
        "service": "Gemini API",
    }
