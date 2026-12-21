"""Reusable application dependencies."""

from collections.abc import Iterator

from fastapi import HTTPException, Request

from backend.app.core.database import Database
from backend.app.services.incident import IncidentService


def get_incident_service(
    request: Request,
) -> Iterator[IncidentService]:
    """Provide an incident service for each request."""

    database: Database | None = getattr(
        request.app.state,
        "database",
        None,
    )

    if database is None:
        raise HTTPException(
            status_code=503,
            detail="Database service is unavailable.",
        )

    with database.session() as session:
        yield IncidentService(session)
