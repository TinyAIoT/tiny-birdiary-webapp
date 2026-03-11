"""
SQLAlchemy database models for bird sightings.
"""

from datetime import datetime
from typing import List, Optional

from sqlalchemy import ForeignKey, String, Integer, Float, DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class BirdSighting(Base):
    """
    Represents a single bird sighting event.
    Contains metadata and reference to the generated GIF.
    """
    __tablename__ = "bird_sightings"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bird_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    weight_g: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    box_id: Mapped[str] = mapped_column(String(50), nullable=False, default="box_01", index=True)
    gif_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, 
        nullable=False, 
        server_default=func.now()
    )
    
    # Relationship to individual images
    images: Mapped[List["SightingImage"]] = relationship(
        "SightingImage",
        back_populates="sighting",
        cascade="all, delete-orphan",
        order_by="SightingImage.sequence_num"
    )
    
    def __repr__(self) -> str:
        return f"<BirdSighting(id={self.id}, bird={self.bird_name}, at={self.captured_at})>"


class SightingImage(Base):
    """
    Represents an individual image frame within a sighting.
    Typically 16 frames per sighting.
    """
    __tablename__ = "sighting_images"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sighting_id: Mapped[int] = mapped_column(
        Integer, 
        ForeignKey("bird_sightings.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    sequence_num: Mapped[int] = mapped_column(Integer, nullable=False)
    image_path: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, 
        nullable=False, 
        server_default=func.now()
    )
    
    # Relationship back to sighting
    sighting: Mapped["BirdSighting"] = relationship(
        "BirdSighting",
        back_populates="images"
    )
    
    def __repr__(self) -> str:
        return f"<SightingImage(id={self.id}, sighting={self.sighting_id}, seq={self.sequence_num})>"
