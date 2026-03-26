#!/usr/bin/env python
"""
Quick server starter script
"""
import uvicorn
import sys

if __name__ == "__main__":
    print("🚀 Starting DocuMind FastAPI server...")
    try:
        uvicorn.run(
            "app.main:app",
            host="0.0.0.0",
            port=8000,
            reload=True,
            log_level="info"
        )
    except Exception as e:
        print(f"❌ Error starting server: {e}")
        sys.exit(1)
