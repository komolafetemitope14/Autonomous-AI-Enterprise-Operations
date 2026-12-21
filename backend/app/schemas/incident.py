"""Request and response schemas for incident management."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.app.models import (
    IncidentSeverity,
    IncidentStatus,
)


class IncidentCreate(BaseModel):
    """Validated data for creating an incident."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    title: str = Field(
        min_length=1,
        max_length=200,
    )

    description: str = Field(
        min_length=1,
        max_length=10000,
    )

    severity: IncidentSeverity

    affected_service: str = Field(
        min_length=1,
        max_length=200,
    )

    source: str = Field(
        min_length=1,
        max_length=100,
    )


class IncidentStatusUpdate(BaseModel):
    """Validated request for updating incident status."""

    model_config = ConfigDict(
        extra="forbid",
    )

    status: IncidentStatus


class IncidentResponse(BaseModel):
    """Public representation of an incident."""

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID

    title: str

    description: str

    severity: IncidentSeverity

    status: IncidentStatus

    affected_service: str

    source: str

    created_at: datetime

    updated_at: datetime

    resolved_at: datetime | None


class IncidentListResponse(BaseModel):
    """Paginated incident collection."""

    items: list[IncidentResponse]

    total: int = Field(
        ge=0,
    )

    limit: int = Field(
        ge=1,
        le=100,
    )

    offset: int = Field(
        ge=0,
    )
