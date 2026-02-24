"""
FastAPI application entry point.
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.config import settings
from app.database import init_db, close_db
from app.mqtt_service import mqtt_service
from app.websocket_manager import ws_manager
from app.routers import sightings_router

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Path to frontend directory (check Docker location first, then relative)
_docker_frontend = Path("/app/frontend")
_dev_frontend = Path(__file__).parent.parent.parent / "frontend"
FRONTEND_DIR = _docker_frontend if _docker_frontend.exists() else _dev_frontend


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager.
    Handles startup and shutdown events.
    """
    # Startup
    logger.info("Starting TinyBirdiary backend...")
    
    # Ensure data directories exist
    settings.gif_path.mkdir(parents=True, exist_ok=True)
    settings.image_path.mkdir(parents=True, exist_ok=True)
    
    # Initialize database
    await init_db()
    logger.info("Database initialized")
    
    # Start MQTT service
    try:
        await mqtt_service.start()
    except Exception as e:
        logger.error(f"Failed to start MQTT service: {e}")
        logger.warning("Continuing without MQTT (for development/testing)")
    
    yield
    
    # Shutdown
    logger.info("Shutting down TinyBirdiary backend...")
    await mqtt_service.stop()
    await close_db()
    logger.info("Shutdown complete")


# Create FastAPI app
app = FastAPI(
    title="TinyBirdiary API",
    description="API for viewing bird sightings captured by ESP32-CAM microcontrollers",
    version="0.1.0",
    lifespan=lifespan
)

# Configure CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Adjust in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(sightings_router)

# Mount static files for serving GIFs and images directly (optional)
# This allows direct access like /static/gifs/sighting_1.gif
if settings.gif_path.exists():
    app.mount("/static/gifs", StaticFiles(directory=str(settings.gif_path)), name="gifs")
if settings.image_path.exists():
    app.mount("/static/images", StaticFiles(directory=str(settings.image_path)), name="images")


# =============================================================================
# WebSocket Endpoint
# =============================================================================

@app.websocket("/ws/live")
async def websocket_endpoint(websocket: WebSocket):
    """
    WebSocket endpoint for real-time sighting updates.
    
    Events sent:
    - new_sighting: When a new bird classification is received
    - sighting_complete: When a sighting's GIF is generated
    """
    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep connection alive, handle incoming messages if needed
            data = await websocket.receive_text()
            # Could handle ping/pong or other client messages here
            logger.debug(f"WebSocket received: {data}")
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


# =============================================================================
# Health Check
# =============================================================================

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "tinybirdiary"}


# =============================================================================
# Frontend Serving
# =============================================================================

# Serve frontend static files (CSS, JS)
if FRONTEND_DIR.exists():
    if (FRONTEND_DIR / "css").exists():
        app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
    if (FRONTEND_DIR / "js").exists():
        app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")


@app.get("/")
async def serve_frontend():
    """Serve the frontend application."""
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {
        "name": "TinyBirdiary API",
        "version": "0.1.0",
        "docs": "/docs",
        "health": "/health",
        "note": "Frontend not found. Place index.html in ../frontend/"
    }
