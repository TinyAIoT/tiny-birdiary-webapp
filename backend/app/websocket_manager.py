"""
WebSocket connection manager for real-time updates.
"""

import json
import logging
from typing import List, Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class WebSocketManager:
    """
    Manages WebSocket connections for broadcasting real-time updates.
    """
    
    def __init__(self):
        self.active_connections: List[WebSocket] = []
    
    async def connect(self, websocket: WebSocket) -> None:
        """Accept a new WebSocket connection."""
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(f"WebSocket connected. Total connections: {len(self.active_connections)}")
    
    def disconnect(self, websocket: WebSocket) -> None:
        """Remove a WebSocket connection."""
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info(f"WebSocket disconnected. Total connections: {len(self.active_connections)}")
    
    async def broadcast(self, event: str, data: Any) -> None:
        """
        Broadcast a message to all connected clients.
        
        Args:
            event: Event type (e.g., "new_sighting", "sighting_complete")
            data: Event data (will be JSON serialized)
        """
        if not self.active_connections:
            return
        
        message = json.dumps({
            "event": event,
            "data": data
        }, default=str)  # default=str handles datetime serialization
        
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_text(message)
            except Exception as e:
                logger.warning(f"Failed to send WebSocket message: {e}")
                disconnected.append(connection)
        
        # Clean up disconnected clients
        for conn in disconnected:
            self.disconnect(conn)
    
    async def send_new_sighting(
        self,
        sighting_id: int,
        bird_name: str,
        box_id: str,
        captured_at: str,
        confidence: float = None,
        weight_g: float = None,
        gif_path: str = None
    ) -> None:
        """
        Broadcast a new sighting notification.
        
        Args:
            sighting_id: The sighting ID
            bird_name: Name of the bird species
            box_id: Birdhouse identifier
            captured_at: Timestamp string
            confidence: Classification confidence (0-1)
            weight_g: Bird weight in grams
            gif_path: Path to the GIF (if complete)
        """
        await self.broadcast("new_sighting", {
            "sighting_id": sighting_id,
            "bird_name": bird_name,
            "box_id": box_id,
            "captured_at": captured_at,
            "confidence": confidence,
            "weight_g": weight_g,
            "gif_path": gif_path
        })
    
    async def send_sighting_complete(
        self,
        sighting_id: int,
        gif_path: str,
        image_count: int
    ) -> None:
        """
        Broadcast that a sighting is complete (GIF generated).
        
        Args:
            sighting_id: The sighting ID
            gif_path: Path to the generated GIF
            image_count: Number of frames in the GIF
        """
        await self.broadcast("sighting_complete", {
            "sighting_id": sighting_id,
            "gif_path": gif_path,
            "image_count": image_count
        })


# Global WebSocket manager instance
ws_manager = WebSocketManager()
