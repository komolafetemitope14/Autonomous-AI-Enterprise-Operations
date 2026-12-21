"""REST API endpoints for incident management."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.api.dependencies import get_incident_service
from backend.app.models import IncidentSeverity, IncidentStatus
from backend.app.schemas.incident import (
    IncidentCreate,
    IncidentListResponse,
    IncidentResponse,
    IncidentStatusUpdate,
)
from backend.app.services.incident import (
    IncidentNotFoundError,
    IncidentService,
    InvalidIncidentTransitionError,
)

router = APIRouter(
    prefix="/api/v1/incidents",
    tags=["Incidents"],
    responses={
        503: {"description": "Database service unavailable"},
    },
)


IncidentServiceDependency = Annotated[
    IncidentService,
    Depends(get_incident_service),
]


@router.post(
    "",
    response_model=IncidentResponse,
    status_code=201,
)
def create_incident(
    data: IncidentCreate,
    service: IncidentServiceDependency,
) -> IncidentResponse:
    """Create a new enterprise incident."""

    return service.create(data)


@router.get(
    "",
    response_model=IncidentListResponse,
)
def list_incidents(
    service: IncidentServiceDependency,
    severity: IncidentSeverity | None = None,
    status: IncidentStatus | None = None,
    affected_service: Annotated[
        str | None,
        Query(min_length=1, max_length=200),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 20,
    offset: Annotated[
        int,
        Query(ge=0),
    ] = 0,
) -> IncidentListResponse:
    """List incidents with filtering and pagination."""

    return service.list_incidents(
        severity=severity,
        status=status,
        affected_service=affected_service,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{incident_id}",
    response_model=IncidentResponse,
    responses={
        404: {"description": "Incident not found"},
    },
)
def get_incident(
    incident_id: UUID,
    service: IncidentServiceDependency,
) -> IncidentResponse:
    """Retrieve an incident by its unique identifier."""

    try:
        return service.get(incident_id)

    except IncidentNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc


@router.patch(
    "/{incident_id}/status",
    response_model=IncidentResponse,
    responses={
        404: {"description": "Incident not found"},
        409: {"description": "Invalid status transition"},
    },
)
def update_incident_status(
    incident_id: UUID,
    data: IncidentStatusUpdate,
    service: IncidentServiceDependency,
) -> IncidentResponse:
    """Update an incident lifecycle status."""

    try:
        return service.update_status(
            incident_id,
            data.status,
        )

    except IncidentNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except InvalidIncidentTransitionError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc
