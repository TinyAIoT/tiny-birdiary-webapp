"""
GIF generator for creating animated GIFs from sighting images.
"""

import logging
from pathlib import Path
from typing import List, Optional

from PIL import Image

from app.config import settings

logger = logging.getLogger(__name__)


def generate_gif(
    image_paths: List[Path],
    output_path: Path,
    duration_ms: int = None
) -> Optional[Path]:
    """
    Generate an animated GIF from a list of image paths.
    
    Args:
        image_paths: List of paths to JPEG images (in order)
        output_path: Path where the GIF should be saved
        duration_ms: Duration per frame in milliseconds (default from settings)
    
    Returns:
        Path to generated GIF, or None if generation failed
    """
    if duration_ms is None:
        duration_ms = settings.gif_frame_duration_ms
    
    if not image_paths:
        logger.warning("No images provided for GIF generation")
        return None
    
    try:
        # Load all images
        images: List[Image.Image] = []
        for img_path in image_paths:
            if not img_path.exists():
                logger.warning(f"Image not found: {img_path}")
                continue
            
            img = Image.open(img_path)
            # Convert to RGB if necessary (GIF doesn't support RGBA well)
            if img.mode != "RGB":
                img = img.convert("RGB")
            # Convert to palette mode for better GIF compression
            img = img.convert("P", palette=Image.ADAPTIVE, colors=256)
            images.append(img)
        
        if not images:
            logger.error("No valid images found for GIF generation")
            return None
        
        # Ensure output directory exists
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Save as animated GIF
        images[0].save(
            output_path,
            save_all=True,
            append_images=images[1:],
            duration=duration_ms,
            loop=0  # Loop forever
        )
        
        logger.info(f"Generated GIF with {len(images)} frames: {output_path}")
        return output_path
        
    except Exception as e:
        logger.error(f"Failed to generate GIF: {e}")
        return None


def get_gif_path(sighting_id: int) -> Path:
    """
    Get the standard path for a sighting's GIF.
    
    Args:
        sighting_id: The sighting ID
    
    Returns:
        Path where the GIF should be stored
    """
    return settings.gif_path / f"sighting_{sighting_id}.gif"


def get_image_dir(sighting_id: int) -> Path:
    """
    Get the directory for storing a sighting's images.
    
    Args:
        sighting_id: The sighting ID
    
    Returns:
        Path to the image directory
    """
    return settings.image_path / str(sighting_id)


def get_image_path(sighting_id: int, sequence_num: int) -> Path:
    """
    Get the path for a specific image in a sighting.
    
    Args:
        sighting_id: The sighting ID
        sequence_num: The image sequence number (1-based)
    
    Returns:
        Path where the image should be stored
    """
    return get_image_dir(sighting_id) / f"{sequence_num:03d}.jpg"
