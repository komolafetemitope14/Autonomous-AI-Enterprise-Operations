"""Persistent retry policies for incident event consumers."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import (
    insert as postgresql_insert,
)
from sqlalchemy.dialects.sqlite import (
    insert as sqlite_insert,
)
from sqlalchemy.orm import Session

from backend.app.core.database import Database
from backend.app.models import (
    ConsumerFailure,
    ProcessedEvent,
)
from backend.app.schemas.events import (
    IncidentCreatedEvent,
)


class RetryDecision(StrEnum):
    """Decisions for incoming incident events."""

    PROCESS = "process"
    DEFER = "defer"
    REJECT = "reject"
    COMPLETED = "completed"


def utc_now() -> datetime:
    """Return the current UTC time."""

    return datetime.now(UTC)


class PersistentRetryPolicy:
    """Manage durable consumer retry decisions."""

    def __init__(
        self,
        database: Database,
        max_failures: int = 3,
        base_delay_seconds: int = 5,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if not 1 <= max_failures <= 10:
            raise ValueError("Maximum failures must be between 1 and 10.")

        if not 1 <= base_delay_seconds <= 60:
            raise ValueError("Retry delay must be between 1 and 60 seconds.")

        self.database = database

        self.max_failures = max_failures

        self.base_delay_seconds = base_delay_seconds

        self.clock = clock

    @staticmethod
    def matches(
        record: ConsumerFailure | ProcessedEvent,
        event: IncidentCreatedEvent,
    ) -> bool:
        """Verify that persistent event details match."""

        return (
            record.incident_id == event.payload.incident_id
            and record.event_type == event.event_type
            and record.event_version == event.event_version
        )

    def receipt_decision(
        self,
        session: Session,
        event: IncidentCreatedEvent,
    ) -> RetryDecision | None:
        """Check whether an event has already completed."""

        receipt = session.get(
            ProcessedEvent,
            event.event_id,
        )

        if receipt is None:
            return None

        if not self.matches(receipt, event):
            return RetryDecision.REJECT

        return RetryDecision.COMPLETED

    def retry_delay(
        self,
        failure_count: int,
    ) -> timedelta:
        """Calculate bounded exponential backoff."""

        seconds = min(
            self.base_delay_seconds * (2 ** min(failure_count - 1, 10)),
            60,
        )

        return timedelta(seconds=seconds)

    def before_processing(
        self,
        event: IncidentCreatedEvent,
    ) -> RetryDecision:
        """Determine whether an event can be processed."""

        with self.database.session() as session:
            receipt = self.receipt_decision(
                session,
                event,
            )

            if receipt is not None:
                return receipt

            record = session.get(
                ConsumerFailure,
                event.event_id,
            )

            if record is None:
                return RetryDecision.PROCESS

            if not self.matches(record, event):
                return RetryDecision.REJECT

            if record.exhausted_at is not None:
                return RetryDecision.REJECT

            next_attempt = record.next_attempt_at

            if next_attempt is None:
                raise RuntimeError("Consumer retry state is inconsistent.")

            if next_attempt.tzinfo is None:
                next_attempt = next_attempt.replace(tzinfo=UTC)

            if next_attempt > self.clock():
                return RetryDecision.DEFER

            return RetryDecision.PROCESS

    def record_failure(
        self,
        event: IncidentCreatedEvent,
        error: Exception,
    ) -> RetryDecision:
        """Persist a processing failure and retry decision."""

        with (
            self.database.session() as session,
            session.begin(),
        ):
            receipt = self.receipt_decision(
                session,
                event,
            )

            if receipt is not None:
                return receipt

            dialect = session.get_bind().dialect.name

            if dialect == "postgresql":
                statement = postgresql_insert(ConsumerFailure)

            elif dialect == "sqlite":
                statement = sqlite_insert(ConsumerFailure)

            else:
                raise RuntimeError("Unsupported retry database.")

            now = self.clock()

            error_code = type(error).__name__[:100]

            exhausted = self.max_failures == 1

            statement = (
                statement.values(
                    event_id=event.event_id,
                    incident_id=event.payload.incident_id,
                    event_type=event.event_type,
                    event_version=event.event_version,
                    failure_count=1,
                    first_failed_at=now,
                    last_failed_at=now,
                    next_attempt_at=(None if exhausted else now + self.retry_delay(1)),
                    exhausted_at=(now if exhausted else None),
                    last_error_code=error_code,
                )
                .on_conflict_do_nothing(index_elements=[ConsumerFailure.event_id])
                .returning(ConsumerFailure.event_id)
            )

            inserted_id = session.scalar(statement)

            record = session.scalar(
                select(ConsumerFailure)
                .where(ConsumerFailure.event_id == event.event_id)
                .with_for_update()
            )

            if record is None:
                raise RuntimeError("Consumer failure record unavailable.")

            if not self.matches(record, event):
                return RetryDecision.REJECT

            if record.exhausted_at is not None:
                return RetryDecision.REJECT

            if inserted_id is None:
                now = self.clock()

                record.failure_count += 1

                record.last_failed_at = now

                record.last_error_code = error_code

                if record.failure_count >= self.max_failures:
                    record.exhausted_at = now

                    record.next_attempt_at = None

                    return RetryDecision.REJECT

                record.next_attempt_at = now + self.retry_delay(record.failure_count)

            return RetryDecision.DEFER
