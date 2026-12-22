"""Database operations for persistent outbox events."""

from sqlalchemy.orm import Session

from backend.app.models.event import OutboxEvent
from backend.app.schemas.events import IncidentCreatedEvent


class OutboxRepository:
    """Manage pending incident event records."""

    def __init__(
        self,
        session: Session,
    ) -> None:
        self.session = session

    def enqueue(
        self,
        event: IncidentCreatedEvent,
    ) -> OutboxEvent:
        """Store an event inside the active transaction."""

        record = OutboxEvent(
            event_id=event.event_id,
            incident_id=event.payload.incident_id,
            event_type=event.event_type,
            event_version=event.event_version,
            occurred_at=event.occurred_at,
        )

        self.session.add(record)

        self.session.flush()

        return record
