"""
🚀 Hybrid LLM Service - Intelligent routing between Local & Cloud LLMs

📝 Architecture:
- USE_LOCAL=true  → Ollama (Local development, zero cost, unlimited)
- USE_LOCAL=false → Gemini API (Cloud deployment, production-ready)

🔧 Usage:
from app.services.llm_service import generate_answer_sync, stream_answer

✅ Environment Variables:
- USE_LOCAL: "true" (default) or "false"
- GEMINI_API_KEY: Required when USE_LOCAL=false
"""

import logging
import os
from typing import AsyncGenerator

logger = logging.getLogger(__name__)

# Configuration
USE_LOCAL = os.getenv("USE_LOCAL", "true").lower() == "true"

logger.info(f"🔧 Hybrid LLM Mode: {'LOCAL (Ollama)' if USE_LOCAL else 'CLOUD (Gemini API)'}")

# Import appropriate service based on configuration
if USE_LOCAL:
    from app.services.local_llm_service import (
        generate_answer_sync,
        stream_answer,
        check_ollama_connection as check_connection,
    )
    logger.info("✅ Using LOCAL Ollama service")
else:
    from app.services.gemini_service import (
        generate_answer_sync,
        stream_answer,
        check_gemini_connection as check_connection,
    )
    logger.info("✅ Using CLOUD Gemini API service")


def get_current_mode() -> str:
    """Return current LLM mode (local or cloud)"""
    return "local" if USE_LOCAL else "cloud"


async def health_check() -> dict:
    """Check health of configured LLM service"""
    is_healthy = check_connection()
    return {
        "healthy": is_healthy,
        "mode": get_current_mode(),
        "service": "Ollama (Phi-3)" if USE_LOCAL else "Gemini API",
    }
