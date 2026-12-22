"""Business logic for enterprise incident management."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.models import (
    Incident,
    IncidentSeverity,
    IncidentStatus,
)
from backend.app.repositories.incident import (
    IncidentRepository,
)
from backend.app.repositories.outbox import (
    OutboxRepository,
)
from backend.app.schemas.events import (
    create_incident_created_event,
)
from backend.app.schemas.incident import (
    IncidentCreate,
    IncidentListResponse,
    IncidentResponse,
)


class IncidentNotFoundError(Exception):
    """Raised when an incident does not exist."""


class InvalidIncidentTransitionError(Exception):
    """Raised when a status transition is not permitted."""


ALLOWED_TRANSITIONS = {
    IncidentStatus.OPEN: {
        IncidentStatus.ACKNOWLEDGED,
    },
    IncidentStatus.ACKNOWLEDGED: {
        IncidentStatus.INVESTIGATING,
    },
    IncidentStatus.INVESTIGATING: {
        IncidentStatus.MITIGATED,
        IncidentStatus.RESOLVED,
    },
    IncidentStatus.MITIGATED: {
        IncidentStatus.INVESTIGATING,
        IncidentStatus.RESOLVED,
    },
    IncidentStatus.RESOLVED: {
        IncidentStatus.CLOSED,
    },
    IncidentStatus.CLOSED: set(),
}


class IncidentService:
    """Manage incident operations and lifecycle rules."""

    def __init__(
        self,
        session: Session,
    ) -> None:
        self.session = session

        self.repository = IncidentRepository(session)

        self.outbox = OutboxRepository(session)

    def create(
        self,
        data: IncidentCreate,
    ) -> IncidentResponse:
        """Create an incident and its outbox event atomically."""

        incident = Incident(
            title=data.title,
            description=data.description,
            severity=data.severity,
            affected_service=data.affected_service,
            source=data.source,
            status=IncidentStatus.OPEN,
        )

        try:
            incident = self.repository.save(incident)

            response = IncidentResponse.model_validate(incident)

            event = create_incident_created_event(incident.id)

            self.outbox.enqueue(event)

            self.session.commit()

        except Exception:
            self.session.rollback()
            raise

        return response

    def get(
        self,
        incident_id: UUID,
    ) -> IncidentResponse:
        """Retrieve an existing incident."""

        incident = self.repository.get(incident_id)

        if incident is None:
            raise IncidentNotFoundError(f"Incident {incident_id} was not found.")

        return IncidentResponse.model_validate(incident)

    def list_incidents(
        self,
        *,
        severity: IncidentSeverity | None = None,
        status: IncidentStatus | None = None,
        affected_service: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> IncidentListResponse:
        """List incidents using optional filters."""

        if not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100.")

        if offset < 0:
            raise ValueError("Offset must not be negative.")

        incidents, total = self.repository.list_incidents(
            severity=severity,
            status=status,
            affected_service=affected_service,
            limit=limit,
            offset=offset,
        )

        return IncidentListResponse(
            items=[IncidentResponse.model_validate(incident) for incident in incidents],
            total=total,
            limit=limit,
            offset=offset,
        )

    def update_status(
        self,
        incident_id: UUID,
        new_status: IncidentStatus,
    ) -> IncidentResponse:
        """Validate and apply an incident status change."""

        try:
            incident = self.repository.get(
                incident_id,
                for_update=True,
            )

            if incident is None:
                raise IncidentNotFoundError(f"Incident {incident_id} was not found.")

            current_status = incident.status

            if current_status != new_status:
                allowed = ALLOWED_TRANSITIONS[current_status]

                if new_status not in allowed:
                    raise InvalidIncidentTransitionError(
                        "Cannot transition incident "
                        f"from {current_status.value} "
                        f"to {new_status.value}."
                    )

                incident.status = new_status

                if new_status == IncidentStatus.RESOLVED:
                    incident.resolved_at = datetime.now(UTC)

                incident = self.repository.save(incident)

            response = IncidentResponse.model_validate(incident)

            self.session.commit()

        except Exception:
            self.session.rollback()
            raise

        return response
