"""Versioned event schemas for enterprise operations."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import (
    UUID4,
    AwareDatetime,
    BaseModel,
    ConfigDict,
)


class IncidentCreatedPayload(BaseModel):
    """Data associated with a newly created incident."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    incident_id: UUID


class IncidentCreatedEvent(BaseModel):
    """Version 1.0 incident creation event."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    event_id: UUID4

    event_type: Literal["incident.created"]

    event_version: Literal["1.0"]

    occurred_at: AwareDatetime

    payload: IncidentCreatedPayload


def create_incident_created_event(
    incident_id: UUID,
) -> IncidentCreatedEvent:
    """Create a validated incident creation event."""

    return IncidentCreatedEvent(
        event_id=uuid4(),
        event_type="incident.created",
        event_version="1.0",
        occurred_at=datetime.now(UTC),
        payload=IncidentCreatedPayload(
            incident_id=incident_id,
        ),
    )
