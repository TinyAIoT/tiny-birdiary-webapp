"""
API endpoints for bird sightings.
"""

from datetime import datetime, date
from pathlib import Path
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import BirdSighting, SightingImage
from app.schemas import (
    BirdSightingResponse,
    BirdSightingDetailResponse,
    PaginatedResponse,
    StatsResponse,
    BirdCount,
    SightingImageResponse
)
from app.config import settings

router = APIRouter(prefix="/api", tags=["sightings"])


# =============================================================================
# Sightings Endpoints
# =============================================================================

@router.get("/sightings", response_model=PaginatedResponse)
async def list_sightings(
    bird_name: Optional[str] = Query(None, description="Filter by bird species"),
    box_id: Optional[str] = Query(None, description="Filter by birdhouse ID"),
    from_date: Optional[date] = Query(None, description="Filter from date"),
    to_date: Optional[date] = Query(None, description="Filter to date"),
    min_confidence: Optional[float] = Query(None, ge=0, le=1, description="Minimum confidence (0-1)"),
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    db: AsyncSession = Depends(get_db)
):
    """
    List all bird sightings with optional filters and pagination.
    Returns newest sightings first.
    """
    # Build query
    query = select(BirdSighting)
    count_query = select(func.count(BirdSighting.id))
    
    # Apply filters
    if bird_name:
        query = query.where(BirdSighting.bird_name.ilike(f"%{bird_name}%"))
        count_query = count_query.where(BirdSighting.bird_name.ilike(f"%{bird_name}%"))
    
    if box_id:
        query = query.where(BirdSighting.box_id == box_id)
        count_query = count_query.where(BirdSighting.box_id == box_id)
    
    if from_date:
        from_datetime = datetime.combine(from_date, datetime.min.time())
        query = query.where(BirdSighting.captured_at >= from_datetime)
        count_query = count_query.where(BirdSighting.captured_at >= from_datetime)
    
    if to_date:
        to_datetime = datetime.combine(to_date, datetime.max.time())
        query = query.where(BirdSighting.captured_at <= to_datetime)
        count_query = count_query.where(BirdSighting.captured_at <= to_datetime)
    
    if min_confidence is not None:
        query = query.where(BirdSighting.confidence >= min_confidence)
        count_query = count_query.where(BirdSighting.confidence >= min_confidence)
    
    # Get total count
    total_result = await db.execute(count_query)
    total = total_result.scalar()
    
    # Apply pagination and ordering
    offset = (page - 1) * limit
    query = query.order_by(desc(BirdSighting.captured_at)).offset(offset).limit(limit)
    
    # Execute query
    result = await db.execute(query)
    sightings = result.scalars().all()
    
    # Calculate total pages
    pages = (total + limit - 1) // limit if total > 0 else 1
    
    return PaginatedResponse(
        items=[BirdSightingResponse.model_validate(s) for s in sightings],
        total=total,
        page=page,
        limit=limit,
        pages=pages
    )


@router.get("/sightings/{sighting_id}", response_model=BirdSightingDetailResponse)
async def get_sighting(
    sighting_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Get a single sighting with all its images."""
    query = (
        select(BirdSighting)
        .where(BirdSighting.id == sighting_id)
        .options(selectinload(BirdSighting.images))
    )
    result = await db.execute(query)
    sighting = result.scalar_one_or_none()
    
    if not sighting:
        raise HTTPException(status_code=404, detail="Sighting not found")
    
    return BirdSightingDetailResponse.model_validate(sighting)


@router.delete("/sightings/{sighting_id}")
async def delete_sighting(
    sighting_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Delete a sighting and all its associated images."""
    import shutil
    from app.gif_generator import get_image_dir, get_gif_path
    
    # Get the sighting
    result = await db.execute(
        select(BirdSighting).where(BirdSighting.id == sighting_id)
    )
    sighting = result.scalar_one_or_none()
    
    if not sighting:
        raise HTTPException(status_code=404, detail="Sighting not found")
    
    # Delete image directory if exists
    image_dir = get_image_dir(sighting_id)
    if image_dir.exists():
        shutil.rmtree(image_dir)
    
    # Delete GIF file if exists
    gif_path = get_gif_path(sighting_id)
    if gif_path.exists():
        gif_path.unlink()
    
    # Delete from database (cascades to images)
    await db.delete(sighting)
    await db.commit()
    
    return {"message": "Sighting deleted", "id": sighting_id}


@router.get("/sightings/{sighting_id}/gif")
async def get_sighting_gif(
    sighting_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Serve the GIF file for a sighting."""
    result = await db.execute(
        select(BirdSighting).where(BirdSighting.id == sighting_id)
    )
    sighting = result.scalar_one_or_none()
    
    if not sighting:
        raise HTTPException(status_code=404, detail="Sighting not found")
    
    if not sighting.gif_path:
        raise HTTPException(status_code=404, detail="GIF not yet generated")
    
    gif_path = Path(sighting.gif_path)
    if not gif_path.exists():
        raise HTTPException(status_code=404, detail="GIF file not found")
    
    return FileResponse(
        gif_path,
        media_type="image/gif",
        filename=f"sighting_{sighting_id}.gif"
    )


@router.get("/sightings/{sighting_id}/images/{sequence_num}")
async def get_sighting_image(
    sighting_id: int,
    sequence_num: int,
    db: AsyncSession = Depends(get_db)
):
    """Serve an individual image from a sighting."""
    result = await db.execute(
        select(SightingImage)
        .where(SightingImage.sighting_id == sighting_id)
        .where(SightingImage.sequence_num == sequence_num)
    )
    image = result.scalar_one_or_none()
    
    if not image:
        raise HTTPException(status_code=404, detail="Image not found")
    
    image_path = Path(image.image_path)
    if not image_path.exists():
        raise HTTPException(status_code=404, detail="Image file not found")
    
    return FileResponse(
        image_path,
        media_type="image/jpeg",
        filename=f"sighting_{sighting_id}_{sequence_num:03d}.jpg"
    )


# =============================================================================
# Bird Species Endpoints
# =============================================================================

@router.get("/birds", response_model=List[str])
async def list_birds(db: AsyncSession = Depends(get_db)):
    """List all unique bird species that have been sighted."""
    result = await db.execute(
        select(BirdSighting.bird_name)
        .distinct()
        .order_by(BirdSighting.bird_name)
    )
    return [row[0] for row in result.all()]


# =============================================================================
# Box Endpoints (for future multi-box support)
# =============================================================================

@router.get("/boxes", response_model=List[str])
async def list_boxes(db: AsyncSession = Depends(get_db)):
    """List all registered birdhouse IDs."""
    result = await db.execute(
        select(BirdSighting.box_id)
        .distinct()
        .order_by(BirdSighting.box_id)
    )
    return [row[0] for row in result.all()]


# =============================================================================
# Statistics Endpoints
# =============================================================================

@router.get("/stats", response_model=StatsResponse)
async def get_stats(db: AsyncSession = Depends(get_db)):
    """Get statistics about bird sightings."""
    # Total sightings
    total_result = await db.execute(select(func.count(BirdSighting.id)))
    total_sightings = total_result.scalar()
    
    # Unique birds
    unique_result = await db.execute(
        select(func.count(func.distinct(BirdSighting.bird_name)))
    )
    unique_birds = unique_result.scalar()
    
    # Sightings today
    today_start = datetime.combine(date.today(), datetime.min.time())
    today_result = await db.execute(
        select(func.count(BirdSighting.id))
        .where(BirdSighting.captured_at >= today_start)
    )
    sightings_today = today_result.scalar()
    
    # Bird counts (top 10)
    counts_result = await db.execute(
        select(BirdSighting.bird_name, func.count(BirdSighting.id).label('count'))
        .group_by(BirdSighting.bird_name)
        .order_by(desc('count'))
        .limit(10)
    )
    bird_counts = [
        BirdCount(bird_name=row[0], count=row[1])
        for row in counts_result.all()
    ]
    
    return StatsResponse(
        total_sightings=total_sightings,
        unique_birds=unique_birds,
        sightings_today=sightings_today,
        bird_counts=bird_counts
    )
