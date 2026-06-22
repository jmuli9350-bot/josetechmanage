"""Pydantic schemas for tech asset management."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator


class AssetStatus(str, Enum):
    ACTIVE = "active"
    MAINTENANCE = "maintenance"
    RETIRED = "retired"
    PROVISIONING = "provisioning"


class AssetCategory(str, Enum):
    SERVER = "server"
    LAPTOP = "laptop"
    NETWORK = "network"
    STORAGE = "storage"
    SOFTWARE = "software"


class AssetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    category: AssetCategory
    serial_number: str = Field(..., min_length=1, max_length=100)
    assigned_to: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=200)
    purchase_cost: float | None = Field(default=None, ge=0)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be blank or whitespace-only")
        return v.strip()


class AssetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: AssetStatus | None = None
    assigned_to: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=200)


class AssetResponse(BaseModel):
    id: int
    name: str
    category: AssetCategory
    status: AssetStatus
    serial_number: str
    assigned_to: str | None
    location: str | None
    purchase_cost: float | None
    created_at: datetime
    updated_at: datetime


class ErrorResponse(BaseModel):
    """Standard error response body."""

    error_code: str
    detail: str
    context: dict | None = None
