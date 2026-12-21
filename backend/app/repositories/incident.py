"""Database operations for enterprise incidents."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import (
    Incident,
    IncidentSeverity,
    IncidentStatus,
)


class IncidentRepository:
    """Manage incident database operations."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, incident: Incident) -> Incident:
        """Save and refresh an incident record."""

        self.session.add(incident)
        self.session.flush()
        self.session.refresh(incident)

        return incident

    def get(
        self,
        incident_id: UUID,
        *,
        for_update: bool = False,
    ) -> Incident | None:
        """Retrieve an incident by its unique identifier."""

        if for_update:
            return self.session.get(
                Incident,
                incident_id,
                populate_existing=True,
                with_for_update=True,
            )

        return self.session.get(
            Incident,
            incident_id,
        )

    def list_incidents(
        self,
        *,
        severity: IncidentSeverity | None = None,
        status: IncidentStatus | None = None,
        affected_service: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Incident], int]:
        """Retrieve filtered and paginated incidents."""

        conditions = []

        if severity is not None:
            conditions.append(Incident.severity == severity)

        if status is not None:
            conditions.append(Incident.status == status)

        if affected_service is not None:
            conditions.append(Incident.affected_service == affected_service)

        count_statement = select(func.count()).select_from(Incident).where(*conditions)

        total = self.session.execute(count_statement).scalar_one()

        statement = (
            select(Incident)
            .where(*conditions)
            .order_by(
                Incident.created_at.desc(),
                Incident.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )

        incidents = list(self.session.scalars(statement).all())

        return incidents, total
