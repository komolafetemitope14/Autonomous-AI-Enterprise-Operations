"""Create investigation jobs from incident events."""

from sqlalchemy.orm import Session

from backend.app.models import (
    Incident,
    InvestigationJob,
    InvestigationStatus,
    OutboxEvent,
)
from backend.app.schemas.events import IncidentCreatedEvent


class InvestigationIncidentNotFoundError(Exception):
    """The incident associated with an event does not exist."""


class InvestigationSourceEventError(Exception):
    """The event does not match an authoritative outbox record."""


def queue_investigation(
    session: Session,
    event: IncidentCreatedEvent,
) -> None:
    """Create a persistent investigation job transactionally."""

    incident = session.get(
        Incident,
        event.payload.incident_id,
    )

    if incident is None:
        raise InvestigationIncidentNotFoundError(
            "The incident associated with this event does not exist."
        )

    source_event = session.get(
        OutboxEvent,
        event.event_id,
    )

    if (
        source_event is None
        or source_event.incident_id != incident.id
        or source_event.event_type != event.event_type
        or source_event.event_version != event.event_version
    ):
        raise InvestigationSourceEventError(
            "The event does not match the original outbox record."
        )

    job = InvestigationJob(
        incident_id=incident.id,
        source_event_id=event.event_id,
        status=InvestigationStatus.PENDING,
    )

    session.add(job)

    session.flush()
