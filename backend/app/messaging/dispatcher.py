"""Reliable dispatch of persistent outbox events."""

from datetime import UTC, datetime, timedelta
from enum import StrEnum

from pydantic import ValidationError
from sqlalchemy import func, select

from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.core.messaging import (
    RabbitMQ,
    RabbitMQSettings,
)
from backend.app.messaging.publisher import (
    EventPublisher,
    EventPublishError,
)
from backend.app.models.event import OutboxEvent
from backend.app.schemas.events import (
    IncidentCreatedEvent,
    IncidentCreatedPayload,
)


class DispatchOutcome(StrEnum):
    """Possible outbox dispatch outcomes."""

    EMPTY = "empty"
    PUBLISHED = "published"
    RETRY_SCHEDULED = "retry_scheduled"
    FAILED = "failed"


class OutboxDispatcher:
    """Publish pending outbox events to RabbitMQ."""

    def __init__(
        self,
        database: Database,
        publisher: EventPublisher,
        max_attempts: int = 5,
    ) -> None:
        if not 1 <= max_attempts <= 10:
            raise ValueError("Maximum attempts must be between 1 and 10.")

        self.database = database
        self.publisher = publisher
        self.max_attempts = max_attempts

    @staticmethod
    def restore_event(
        record: OutboxEvent,
    ) -> IncidentCreatedEvent:
        """Reconstruct the original validated event."""

        occurred_at = record.occurred_at

        # SQLite may return naive datetimes during
        # unit tests. Application events use UTC.
        if occurred_at.tzinfo is None:
            occurred_at = occurred_at.replace(tzinfo=UTC)

        return IncidentCreatedEvent(
            event_id=record.event_id,
            event_type=record.event_type,
            event_version=record.event_version,
            occurred_at=occurred_at,
            payload=IncidentCreatedPayload(incident_id=record.incident_id),
        )

    def dispatch_one(self) -> DispatchOutcome:
        """Dispatch one eligible outbox event."""

        with (
            self.database.session() as session,
            session.begin(),
        ):
            statement = (
                select(OutboxEvent)
                .where(
                    OutboxEvent.published_at.is_(None),
                    OutboxEvent.failed_at.is_(None),
                    OutboxEvent.available_at <= func.now(),
                )
                .order_by(
                    OutboxEvent.available_at,
                    OutboxEvent.created_at,
                    OutboxEvent.event_id,
                )
                .limit(1)
                .with_for_update(skip_locked=True)
            )

            record = session.scalar(statement)

            if record is None:
                return DispatchOutcome.EMPTY

            if record.attempt_count >= self.max_attempts:
                record.failed_at = datetime.now(UTC)

                record.last_error = "MaximumAttemptsExceeded"

                return DispatchOutcome.FAILED

            record.attempt_count += 1

            try:
                event = self.restore_event(record)

            except ValidationError:
                record.failed_at = datetime.now(UTC)

                record.last_error = "InvalidEventSchema"

                return DispatchOutcome.FAILED

            try:
                self.publisher.publish(event)

            except EventPublishError as exc:
                now = datetime.now(UTC)

                record.last_error = type(exc).__name__[:100]

                if record.attempt_count >= self.max_attempts:
                    record.failed_at = now

                    return DispatchOutcome.FAILED

                delay = min(
                    5 * (2 ** (record.attempt_count - 1)),
                    60,
                )

                record.available_at = now + timedelta(
                    seconds=delay,
                )

                return DispatchOutcome.RETRY_SCHEDULED

            record.published_at = datetime.now(UTC)

            record.last_error = None

            return DispatchOutcome.PUBLISHED


def main() -> None:
    """Dispatch one pending event."""

    database = Database.from_settings(Settings())

    broker = RabbitMQ(RabbitMQSettings())

    publisher = EventPublisher(broker)

    dispatcher = OutboxDispatcher(
        database,
        publisher,
    )

    try:
        outcome = dispatcher.dispatch_one()

        print("Outbox dispatch outcome:", outcome.value)

    finally:
        database.close()


if __name__ == "__main__":
    main()
