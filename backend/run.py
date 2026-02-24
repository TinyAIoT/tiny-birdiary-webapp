#!/usr/bin/env python3
"""
Startup script for TinyBirdiary backend.
"""

import uvicorn
from pathlib import Path

# Ensure we're in the backend directory for relative paths
import os
os.chdir(Path(__file__).parent)


def main():
    """Run the FastAPI application."""
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,  # Enable auto-reload during development
        log_level="info"
    )


if __name__ == "__main__":
    main()
