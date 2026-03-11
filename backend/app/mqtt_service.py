"""
MQTT subscriber service for receiving bird images and classifications.

Workflow:
1. Images arrive → buffer them in memory
2. Classification arrives → wait a short grace period for any straggler images
3. After grace period → create sighting, save buffered images, generate GIF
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

    # Seconds to wait after classification for straggler images
    CLASSIFICATION_GRACE = 1.5

    def __init__(self):
        self.client: Optional[mqtt.Client] = None
        self._image_buffer: list[bytes] = []
        self._pending_classification: Optional[tuple] = None  # (bird_name, confidence, weight_g)
        self._process_task: Optional[asyncio.Task] = None
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self._running = False
    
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
    
    def _parse_classification(self, raw: str) -> tuple[str, float | None, float | None]:
        """
        Parse classification payload in format 'species_name,confidence,weight_g'.
        Example: 'parus_major,0.9922,18.5' -> ('Parus Major', 0.9922, 18.5)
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
        
        weight_g = None
        if len(parts) > 2:
            try:
                weight_g = float(parts[2].strip())
            except ValueError:
                logger.warning(f"Could not parse weight: {parts[2]}")
        
        return bird_name, confidence, weight_g
    
    async def _handle_classification(self, payload: bytes) -> None:
        """
        Handle incoming bird classification.
        Stores the classification and schedules processing after a short grace
        period so any straggler images that arrive just after the classification
        are still included.
        """
        try:
            raw = payload.decode(errors='ignore').strip()
            if not raw:
                logger.warning("Received empty classification")
                return

            bird_name, confidence, weight_g = self._parse_classification(raw)
            logger.info(
                f"Received classification: {bird_name} "
                f"(confidence: {confidence}, weight: {weight_g}g) — "
                f"waiting {self.CLASSIFICATION_GRACE}s for straggler images"
            )

            # Store pending classification (overwrite if a new one arrives)
            self._pending_classification = (bird_name, confidence, weight_g)

            # Cancel any previously scheduled processing task
            if self._process_task and not self._process_task.done():
                self._process_task.cancel()

            self._process_task = asyncio.create_task(self._process_after_grace())

        except Exception as e:
            logger.error(f"Error handling classification: {e}")

    async def _process_after_grace(self) -> None:
        """Wait for the grace period then create and finalize the sighting."""
        try:
            await asyncio.sleep(self.CLASSIFICATION_GRACE)

            if self._pending_classification is None:
                return

            bird_name, confidence, weight_g = self._pending_classification
            self._pending_classification = None

            if not self._image_buffer:
                logger.warning("Grace period elapsed but no buffered images — skipping sighting")
                return

            # Snapshot and clear the buffer
            image_payloads = self._image_buffer
            self._image_buffer = []

            logger.info(f"Processing sighting: {bird_name} with {len(image_payloads)} image(s)")

            # Create sighting
            async with async_session_maker() as session:
                sighting = BirdSighting(
                    bird_name=bird_name,
                    confidence=confidence,
                    weight_g=weight_g,
                    captured_at=datetime.now(),
                    box_id=settings.default_box_id,
                    image_count=len(image_payloads)
                )
                session.add(sighting)
                await session.commit()
                await session.refresh(sighting)

                sighting_id = sighting.id
                logger.info(f"Created sighting: id={sighting_id}, bird={bird_name}")

                # Save buffered images
                for seq_num, img_payload in enumerate(image_payloads, start=1):
                    image_path = get_image_path(sighting_id, seq_num)
                    image_path.parent.mkdir(parents=True, exist_ok=True)
                    with open(image_path, 'wb') as f:
                        f.write(img_payload)

                    image = SightingImage(
                        sighting_id=sighting_id,
                        sequence_num=seq_num,
                        image_path=str(image_path),
                        created_at=datetime.now()
                    )
                    session.add(image)

                await session.commit()

                # Notify WebSocket clients
                await ws_manager.send_new_sighting(
                    sighting_id=sighting_id,
                    bird_name=bird_name,
                    box_id=sighting.box_id,
                    captured_at=sighting.captured_at.isoformat(),
                    confidence=confidence,
                    weight_g=weight_g
                )

            await self._finalize_sighting(sighting_id)

        except asyncio.CancelledError:
            pass  # A newer classification replaced this one
        except Exception as e:
            logger.error(f"Error processing sighting after grace period: {e}")
    
    async def _handle_image(self, payload: bytes) -> None:
        """
        Handle incoming image.
        Buffers the image payload until the classification arrives.
        """
        try:
            self._image_buffer.append(payload)
            logger.info(f"Buffered image #{len(self._image_buffer)}")
        except Exception as e:
            logger.error(f"Error handling image: {e}")
    
    async def _finalize_sighting(self, sighting_id: int) -> None:
        """
        Finalize a sighting by generating a GIF from its saved images.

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

        # Cancel any pending processing task
        if self._process_task and not self._process_task.done():
            self._process_task.cancel()

        if self._image_buffer or self._pending_classification:
            logger.warning(
                f"Stopping with {len(self._image_buffer)} buffered image(s) "
                f"and pending classification {self._pending_classification} — discarding"
            )
            self._image_buffer = []
            self._pending_classification = None

        if self.client:
            self.client.loop_stop()
            self.client.disconnect()
            logger.info("MQTT service stopped")


# Global MQTT service instance
mqtt_service = MQTTService()
