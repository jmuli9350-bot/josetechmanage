"""Site admin API routes for managing schools (clients).

All errors propagate to the global error handler — no silent swallowing.
Admin-specific actions (activate, suspend) have dedicated endpoints
for clarity and audit-trail purposes.
"""

from fastapi import APIRouter, Query

from app.models.school import (
    SchoolCreate,
    SchoolListResponse,
    SchoolPlan,
    SchoolResponse,
    SchoolStatus,
    SchoolUpdate,
)
from app.services.school_service import SchoolService

router = APIRouter(prefix="/admin/schools", tags=["admin-schools"])
service = SchoolService()


@router.post("/", response_model=SchoolResponse, status_code=201)
async def create_school(data: SchoolCreate) -> SchoolResponse:
    """Register a new school (client)."""
    return await service.create_school(data)


@router.get("/", response_model=SchoolListResponse)
async def list_schools(
    status: SchoolStatus | None = Query(default=None),
    plan: SchoolPlan | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> SchoolListResponse:
    """List all schools with optional filters and pagination."""
    return await service.list_schools(
        status=status, plan=plan, search=search, offset=offset, limit=limit
    )


@router.get("/{school_id}", response_model=SchoolResponse)
async def get_school(school_id: int) -> SchoolResponse:
    """Get a single school by ID."""
    return await service.get_school(school_id)


@router.patch("/{school_id}", response_model=SchoolResponse)
async def update_school(school_id: int, data: SchoolUpdate) -> SchoolResponse:
    """Update a school's details."""
    return await service.update_school(school_id, data)


@router.delete("/{school_id}", status_code=204)
async def delete_school(school_id: int) -> None:
    """Delete a school (must be deactivated first)."""
    await service.delete_school(school_id)


@router.post("/{school_id}/activate", response_model=SchoolResponse)
async def activate_school(school_id: int) -> SchoolResponse:
    """Activate a pending or suspended school."""
    return await service.activate_school(school_id)


@router.post("/{school_id}/suspend", response_model=SchoolResponse)
async def suspend_school(school_id: int) -> SchoolResponse:
    """Suspend an active school."""
    return await service.suspend_school(school_id)
