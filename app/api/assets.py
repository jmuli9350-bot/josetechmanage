"""Asset API routes with proper error handling.

Routes delegate to the service layer and let exceptions propagate to the
global error handler. No bare try/except blocks that swallow errors.
"""

from fastapi import APIRouter, Query

from app.models.asset import AssetCreate, AssetResponse, AssetStatus, AssetUpdate
from app.services.asset_service import AssetService

router = APIRouter(prefix="/assets", tags=["assets"])
service = AssetService()


@router.post("/", response_model=AssetResponse, status_code=201)
async def create_asset(data: AssetCreate) -> AssetResponse:
    """Create a new tech asset."""
    return await service.create_asset(data)


@router.get("/", response_model=list[AssetResponse])
async def list_assets(
    status: AssetStatus | None = Query(default=None, description="Filter by status"),
) -> list[AssetResponse]:
    """List all assets with optional status filter."""
    return await service.list_assets(status=status)


@router.get("/{asset_id}", response_model=AssetResponse)
async def get_asset(asset_id: int) -> AssetResponse:
    """Get a single asset by ID."""
    return await service.get_asset(asset_id)


@router.patch("/{asset_id}", response_model=AssetResponse)
async def update_asset(asset_id: int, data: AssetUpdate) -> AssetResponse:
    """Update an asset's mutable fields."""
    return await service.update_asset(asset_id, data)


@router.delete("/{asset_id}", status_code=204)
async def delete_asset(asset_id: int) -> None:
    """Delete an asset (must be retired first)."""
    await service.delete_asset(asset_id)
