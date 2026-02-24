"""
MQTT subscriber service for receiving bird images and classifications.

Workflow:
1. Classification arrives → finalize previous sighting → start new sighting
2. Images arrive → add to current sighting
3. Next classification → finalize, generate GIF, start new
"""

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional
import ssl

import paho.mqtt.client as mqtt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import async_session_maker
from app.models import BirdSighting, SightingImage
from app.gif_generator import generate_gif, get_gif_path, get_image_dir, get_image_path
from app.websocket_manager import ws_manager

logger = logging.getLogger(__name__)


class MQTTService:
    """
    MQTT subscriber that receives bird classifications and images,
    stores them in the database, and generates GIFs.
    """
    
    # Timeout in seconds to auto-finalize a sighting after last image
    SIGHTING_TIMEOUT = 6.0  # Slightly longer than max 5s to be safe
    
    def __init__(self):
        self.client: Optional[mqtt.Client] = None
        self.current_sighting_id: Optional[int] = None
        self.current_image_count: int = 0
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self._running = False
        self._finalize_task: Optional[asyncio.Task] = None
    
    def _on_connect(self, client, userdata, flags, rc, properties=None):
        """Callback when connected to MQTT broker."""
        if rc == 0:
            logger.info("Connected to MQTT broker")
            # Subscribe to topics
            client.subscribe(settings.topic_classification, qos=1)
            client.subscribe(settings.topic_image, qos=1)
            logger.info(f"Subscribed to: {settings.topic_classification}, {settings.topic_image}")
        else:
            logger.error(f"Failed to connect to MQTT broker: rc={rc}")
    
    def _on_disconnect(self, client, userdata, rc, properties=None):
        """Callback when disconnected from MQTT broker."""
        logger.warning(f"Disconnected from MQTT broker: rc={rc}")
        if self._running:
            logger.info("Attempting to reconnect...")
    
    def _on_message(self, client, userdata, msg):
        """
        Callback when a message is received.
        Routes to appropriate handler based on topic.
        """
        try:
            if msg.topic == settings.topic_classification:
                # Run async handler in the event loop
                asyncio.run_coroutine_threadsafe(
                    self._handle_classification(msg.payload),
                    self.loop
                )
            elif msg.topic == settings.topic_image:
                asyncio.run_coroutine_threadsafe(
                    self._handle_image(msg.payload),
                    self.loop
                )
            else:
                logger.warning(f"Unknown topic: {msg.topic}")
        except Exception as e:
            logger.error(f"Error handling message: {e}")
    
    def _parse_classification(self, raw: str) -> tuple[str, float | None]:
        """
        Parse classification payload in format 'species_name,confidence'.
        Example: 'parus_major,0.9922' -> ('Parus Major', 0.9922)
        """
        parts = raw.split(',')
        bird_name = parts[0].strip()
        
        # Convert underscore format to title case (parus_major -> Parus Major)
        bird_name = bird_name.replace('_', ' ').title()
        
        confidence = None
        if len(parts) > 1:
            try:
                confidence = float(parts[1].strip())
            except ValueError:
                logger.warning(f"Could not parse confidence: {parts[1]}")
        
        return bird_name, confidence
    
    def _cancel_finalize_timeout(self) -> None:
        """Cancel any pending finalize timeout."""
        if self._finalize_task and not self._finalize_task.done():
            self._finalize_task.cancel()
            self._finalize_task = None
    
    def _schedule_finalize_timeout(self) -> None:
        """Schedule automatic finalization after timeout."""
        self._cancel_finalize_timeout()
        
        # Capture current sighting ID for the timeout callback
        sighting_id_to_finalize = self.current_sighting_id
        
        async def finalize_after_timeout():
            try:
                await asyncio.sleep(self.SIGHTING_TIMEOUT)
                if self.current_sighting_id == sighting_id_to_finalize and sighting_id_to_finalize is not None:
                    logger.info(f"Auto-finalizing sighting {sighting_id_to_finalize} after timeout")
                    # Clear immediately to prevent race conditions
                    self.current_sighting_id = None
                    self.current_image_count = 0
                    await self._finalize_sighting(sighting_id_to_finalize)
            except asyncio.CancelledError:
                pass  # Timeout was cancelled, another classification arrived
        
        self._finalize_task = asyncio.create_task(finalize_after_timeout())
    
    async def _handle_classification(self, payload: bytes) -> None:
        """
        Handle incoming bird classification.
        Parses format: 'species_name,confidence' (e.g., 'parus_major,0.9922')
        Finalizes previous sighting and starts a new one.
        """
        try:
            raw = payload.decode(errors='ignore').strip()
            if not raw:
                logger.warning("Received empty classification")
                return
            
            bird_name, confidence = self._parse_classification(raw)
            logger.info(f"Received classification: {bird_name} (confidence: {confidence})")
            
            # Cancel any pending timeout and finalize previous sighting if exists
            self._cancel_finalize_timeout()
            sighting_to_finalize = self.current_sighting_id
            # Clear immediately to prevent late images from attaching to old sighting
            self.current_sighting_id = None
            self.current_image_count = 0
            
            if sighting_to_finalize is not None:
                await self._finalize_sighting(sighting_to_finalize)
            
            # Create new sighting
            async with async_session_maker() as session:
                sighting = BirdSighting(
                    bird_name=bird_name,
                    confidence=confidence,
                    captured_at=datetime.now(),
                    box_id=settings.default_box_id,
                    image_count=0
                )
                session.add(sighting)
                await session.commit()
                await session.refresh(sighting)
                
                self.current_sighting_id = sighting.id
                self.current_image_count = 0
                
                logger.info(f"Started new sighting: id={sighting.id}, bird={bird_name}")
                
                # Notify WebSocket clients
                await ws_manager.send_new_sighting(
                    sighting_id=sighting.id,
                    bird_name=bird_name,
                    box_id=sighting.box_id,
                    captured_at=sighting.captured_at.isoformat(),
                    confidence=confidence
                )
                
                # Start timeout for auto-finalization
                self._schedule_finalize_timeout()
                
        except Exception as e:
            logger.error(f"Error handling classification: {e}")
    
    async def _handle_image(self, payload: bytes) -> None:
        """
        Handle incoming image.
        Saves to filesystem and database.
        """
        try:
            if self.current_sighting_id is None:
                logger.warning("Received image but no active sighting")
                return
            
            self.current_image_count += 1
            seq_num = self.current_image_count
            
            # Save image to filesystem
            image_path = get_image_path(self.current_sighting_id, seq_num)
            image_path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(image_path, 'wb') as f:
                f.write(payload)
            
            # Save to database
            async with async_session_maker() as session:
                image = SightingImage(
                    sighting_id=self.current_sighting_id,
                    sequence_num=seq_num,
                    image_path=str(image_path),
                    created_at=datetime.now()
                )
                session.add(image)
                
                # Update image count on sighting
                result = await session.execute(
                    select(BirdSighting).where(BirdSighting.id == self.current_sighting_id)
                )
                sighting = result.scalar_one_or_none()
                if sighting:
                    sighting.image_count = seq_num
                
                await session.commit()
            
            logger.info(f"Saved image {seq_num} for sighting {self.current_sighting_id}")
            
            # Reset the finalize timeout after each image
            self._schedule_finalize_timeout()
            
        except Exception as e:
            logger.error(f"Error handling image: {e}")
    
    async def _finalize_sighting(self, sighting_id: int) -> None:
        """
        Finalize a sighting by generating a GIF.
        
        Args:
            sighting_id: The ID of the sighting to finalize
        """
        logger.info(f"Finalizing sighting {sighting_id}")
        
        try:
            async with async_session_maker() as session:
                # Get all images for this sighting
                result = await session.execute(
                    select(SightingImage)
                    .where(SightingImage.sighting_id == sighting_id)
                    .order_by(SightingImage.sequence_num)
                )
                images = result.scalars().all()
                
                if images:
                    # Generate GIF
                    image_paths = [Path(img.image_path) for img in images]
                    gif_path = get_gif_path(sighting_id)
                    
                    generated_path = generate_gif(image_paths, gif_path)
                    
                    if generated_path:
                        # Update sighting with GIF path
                        result = await session.execute(
                            select(BirdSighting).where(BirdSighting.id == sighting_id)
                        )
                        sighting = result.scalar_one_or_none()
                        if sighting:
                            sighting.gif_path = str(generated_path)
                            await session.commit()
                        
                        # Notify WebSocket clients
                        await ws_manager.send_sighting_complete(
                            sighting_id=sighting_id,
                            gif_path=str(generated_path),
                            image_count=len(images)
                        )
                        
                        logger.info(f"Sighting {sighting_id} finalized with {len(images)} images")
                else:
                    logger.warning(f"Sighting {sighting_id} has no images")
                    
        except Exception as e:
            logger.error(f"Error finalizing sighting: {e}")
    
    async def start(self) -> None:
        """Start the MQTT subscriber service."""
        self.loop = asyncio.get_event_loop()
        self._running = True
        
        # Create MQTT client
        self.client = mqtt.Client(
            client_id=settings.mqtt_client_id,
            protocol=mqtt.MQTTv5
        )
        
        # Set callbacks
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        
        # Enable TLS
        self.client.tls_set(tls_version=ssl.PROTOCOL_TLS)
        
        # Set credentials
        self.client.username_pw_set(settings.mqtt_user, settings.mqtt_password)
        
        # Connect
        try:
            self.client.connect(settings.mqtt_host, settings.mqtt_port)
            self.client.loop_start()
            logger.info("MQTT service started")
        except Exception as e:
            logger.error(f"Failed to start MQTT service: {e}")
            raise
    
    async def stop(self) -> None:
        """Stop the MQTT subscriber service."""
        self._running = False
        
        # Cancel any pending timeout
        self._cancel_finalize_timeout()
        
        # Finalize any pending sighting
        if self.current_sighting_id is not None:
            await self._finalize_sighting()
            self.current_sighting_id = None
        
        if self.client:
            self.client.loop_stop()
            self.client.disconnect()
            logger.info("MQTT service stopped")


# Global MQTT service instance
mqtt_service = MQTTService()
