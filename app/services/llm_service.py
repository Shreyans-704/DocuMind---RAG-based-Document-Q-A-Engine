"""
[DEPRECATED] LLM Service - Previously used Google Gemini API

This file is no longer used. DocuMind now uses:
- Local Ollama + Phi 3 model (app/services/local_llm_service.py)
- For zero API costs and unlimited queries

See OLLAMA_SETUP.md for setup instructions.
"""

import logging

logger = logging.getLogger(__name__)

logger.warning(
    "⚠️ llm_service.py is deprecated. Using local_llm_service.py with Ollama Phi 3 instead."
)
