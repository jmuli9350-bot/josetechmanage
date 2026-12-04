"""Pydantic schemas for school (client) management."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator


class SchoolStatus(str, Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    PENDING = "pending"
    DEACTIVATED = "deactivated"


class SchoolPlan(str, Enum):
    FREE = "free"
    BASIC = "basic"
    PREMIUM = "premium"
    ENTERPRISE = "enterprise"


class SchoolCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    email: str = Field(..., min_length=5, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=500)
    plan: SchoolPlan = SchoolPlan.FREE
    max_students: int = Field(default=100, ge=1, le=100000)
    max_teachers: int = Field(default=20, ge=1, le=10000)

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be blank or whitespace-only")
        return v.strip()

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, v: str) -> str:
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("invalid email format")
        return v.lower().strip()


class SchoolUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    email: str | None = Field(default=None, min_length=5, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=500)
    status: SchoolStatus | None = None
    plan: SchoolPlan | None = None
    max_students: int | None = Field(default=None, ge=1, le=100000)
    max_teachers: int | None = Field(default=None, ge=1, le=10000)


class SchoolResponse(BaseModel):
    id: int
    name: str
    email: str
    phone: str | None
    address: str | None
    status: SchoolStatus
    plan: SchoolPlan
    max_students: int
    max_teachers: int
    created_at: datetime
    updated_at: datetime


class SchoolListResponse(BaseModel):
    schools: list[SchoolResponse]
    total: int
