"""
Pydantic schemas for API request/response validation.
"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


# =============================================================================
# Sighting Image Schemas
# =============================================================================

class SightingImageBase(BaseModel):
    """Base schema for sighting images."""
    sequence_num: int
    image_path: str


class SightingImageResponse(SightingImageBase):
    """Response schema for individual images."""
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    sighting_id: int
    created_at: datetime


# =============================================================================
# Bird Sighting Schemas
# =============================================================================

class BirdSightingBase(BaseModel):
    """Base schema for bird sightings."""
    bird_name: str
    confidence: Optional[float] = None
    weight_g: Optional[float] = None
    box_id: str = "box_01"


class BirdSightingCreate(BirdSightingBase):
    """Schema for creating a new sighting (internal use)."""
    captured_at: datetime


class BirdSightingResponse(BirdSightingBase):
    """Response schema for sighting list (without images)."""
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    captured_at: datetime
    gif_path: Optional[str] = None
    image_count: int
    created_at: datetime


class BirdSightingDetailResponse(BirdSightingResponse):
    """Response schema for single sighting with images."""
    images: List[SightingImageResponse] = []


# =============================================================================
# Query Schemas
# =============================================================================

class SightingFilter(BaseModel):
    """Query parameters for filtering sightings."""
    bird_name: Optional[str] = None
    box_id: Optional[str] = None
    from_date: Optional[datetime] = None
    to_date: Optional[datetime] = None


class PaginationParams(BaseModel):
    """Pagination parameters."""
    page: int = 1
    limit: int = 20


class PaginatedResponse(BaseModel):
    """Generic paginated response wrapper."""
    items: List[BirdSightingResponse]
    total: int
    page: int
    limit: int
    pages: int


# =============================================================================
# Statistics Schemas
# =============================================================================

class BirdCount(BaseModel):
    """Count of sightings per bird species."""
    bird_name: str
    count: int


class StatsResponse(BaseModel):
    """Statistics response."""
    total_sightings: int
    unique_birds: int
    sightings_today: int
    bird_counts: List[BirdCount]


# =============================================================================
# WebSocket Schemas
# =============================================================================

class WebSocketMessage(BaseModel):
    """WebSocket message for real-time updates."""
    event: str  # "new_sighting", "sighting_complete"
    data: dict


class NewSightingEvent(BaseModel):
    """Event data for new sighting notification."""
    sighting_id: int
    bird_name: str
    box_id: str
    captured_at: datetime
    gif_path: Optional[str] = None
