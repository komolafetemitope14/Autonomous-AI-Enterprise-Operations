"""Database operations for processed incident events."""

from sqlalchemy.dialects.postgresql import (
    insert as postgresql_insert,
)
from sqlalchemy.dialects.sqlite import (
    insert as sqlite_insert,
)
from sqlalchemy.orm import Session

from backend.app.models.event import ProcessedEvent
from backend.app.schemas.events import IncidentCreatedEvent


class EventReceiptConflictError(RuntimeError):
    """Raised when an event identifier has conflicting details."""


class ProcessedEventRepository:
    """Manage persistent event-processing receipts."""

    def __init__(
        self,
        session: Session,
    ) -> None:
        self.session = session

    def claim(
        self,
        event: IncidentCreatedEvent,
    ) -> ProcessedEvent | None:
        """Claim an event without committing the transaction."""

        dialect = self.session.get_bind().dialect.name

        if dialect == "postgresql":
            statement = postgresql_insert(ProcessedEvent)

        elif dialect == "sqlite":
            statement = sqlite_insert(ProcessedEvent)

        else:
            raise RuntimeError("Unsupported event-processing database.")

        statement = (
            statement.values(
                event_id=event.event_id,
                incident_id=event.payload.incident_id,
                event_type=event.event_type,
                event_version=event.event_version,
            )
            .on_conflict_do_nothing(index_elements=[ProcessedEvent.event_id])
            .returning(ProcessedEvent.event_id)
        )

        inserted_id = self.session.scalar(statement)

        record = self.session.get(
            ProcessedEvent,
            event.event_id,
        )

        if record is None:
            raise EventReceiptConflictError("Event receipt could not be retrieved.")

        if (
            record.incident_id != event.payload.incident_id
            or record.event_type != event.event_type
            or record.event_version != event.event_version
        ):
            raise EventReceiptConflictError("Event identifier has conflicting details.")

        if inserted_id is None:
            return None

        return record
