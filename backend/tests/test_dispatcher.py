"""Tests for reliable outbox dispatch."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, select

from backend.app.core.database import Base, Database
from backend.app.messaging.dispatcher import (
    DispatchOutcome,
    OutboxDispatcher,
)
from backend.app.messaging.publisher import (
    EventConfirmationError,
)
from backend.app.models import (
    IncidentSeverity,
    OutboxEvent,
)
from backend.app.schemas.incident import IncidentCreate
from backend.app.services.incident import IncidentService


@pytest.fixture
def database() -> Iterator[Database]:
    """Create an isolated database."""

    engine = create_engine("sqlite:///:memory:")

    database = Database(engine)

    try:
        Base.metadata.create_all(engine)

        yield database

    finally:
        database.close()


@pytest.fixture
def pending_event(database):
    """Create an incident with one pending outbox event."""

    with database.session() as session:
        incident = IncidentService(session).create(
            IncidentCreate(
                title="Database unavailable",
                description="Synthetic dispatcher test incident.",
                severity=IncidentSeverity.CRITICAL,
                affected_service="PostgreSQL",
                source="automated-test",
            )
        )

        event = session.scalar(
            select(OutboxEvent).where(OutboxEvent.incident_id == incident.id)
        )

        assert event is not None

        return event.event_id


def test_empty_outbox(database) -> None:
    publisher = Mock()

    dispatcher = OutboxDispatcher(
        database,
        publisher,
    )

    assert dispatcher.dispatch_one() == DispatchOutcome.EMPTY

    publisher.publish.assert_not_called()


def test_successful_dispatch(
    database,
    pending_event,
) -> None:
    publisher = Mock()

    dispatcher = OutboxDispatcher(
        database,
        publisher,
    )

    assert dispatcher.dispatch_one() == DispatchOutcome.PUBLISHED

    publisher.publish.assert_called_once()

    event = publisher.publish.call_args.args[0]

    assert event.event_id == pending_event

    with database.session() as session:
        record = session.get(
            OutboxEvent,
            pending_event,
        )

        assert record.published_at is not None

        assert record.attempt_count == 1

        assert record.failed_at is None

    assert dispatcher.dispatch_one() == DispatchOutcome.EMPTY

    publisher.publish.assert_called_once()


def test_failed_dispatch_schedules_retry(
    database,
    pending_event,
) -> None:
    publisher = Mock()

    publisher.publish.side_effect = EventConfirmationError("Simulated broker failure")

    dispatcher = OutboxDispatcher(
        database,
        publisher,
    )

    assert dispatcher.dispatch_one() == DispatchOutcome.RETRY_SCHEDULED

    with database.session() as session:
        record = session.get(
            OutboxEvent,
            pending_event,
        )

        assert record.attempt_count == 1

        assert record.published_at is None

        assert record.failed_at is None

        assert record.last_error == ("EventConfirmationError")

        assert record.available_at > record.created_at

    assert dispatcher.dispatch_one() == DispatchOutcome.EMPTY


def test_retry_preserves_event_identifier(
    database,
    pending_event,
) -> None:
    publisher = Mock()

    publisher.publish.side_effect = [
        EventConfirmationError("Simulated temporary failure"),
        None,
    ]

    dispatcher = OutboxDispatcher(
        database,
        publisher,
    )

    assert dispatcher.dispatch_one() == DispatchOutcome.RETRY_SCHEDULED

    with (
        database.session() as session,
        session.begin(),
    ):
        record = session.get(
            OutboxEvent,
            pending_event,
        )

        record.available_at = datetime.now(UTC) - timedelta(seconds=1)

    assert dispatcher.dispatch_one() == DispatchOutcome.PUBLISHED

    first = publisher.publish.call_args_list[0].args[0]

    second = publisher.publish.call_args_list[1].args[0]

    assert first == second

    assert first.event_id == pending_event

    with database.session() as session:
        record = session.get(
            OutboxEvent,
            pending_event,
        )

        assert record.attempt_count == 2

        assert record.published_at is not None

        assert record.last_error is None


def test_maximum_attempts_reached(
    database,
    pending_event,
) -> None:
    publisher = Mock()

    publisher.publish.side_effect = EventConfirmationError("Persistent broker failure")

    dispatcher = OutboxDispatcher(
        database,
        publisher,
        max_attempts=1,
    )

    assert dispatcher.dispatch_one() == DispatchOutcome.FAILED

    with database.session() as session:
        record = session.get(
            OutboxEvent,
            pending_event,
        )

        assert record.failed_at is not None

        assert record.published_at is None

        assert record.attempt_count == 1

    assert dispatcher.dispatch_one() == DispatchOutcome.EMPTY


def test_future_event_not_dispatched(
    database,
    pending_event,
) -> None:
    with (
        database.session() as session,
        session.begin(),
    ):
        record = session.get(
            OutboxEvent,
            pending_event,
        )

        record.available_at = datetime.now(UTC) + timedelta(minutes=5)

    publisher = Mock()

    dispatcher = OutboxDispatcher(
        database,
        publisher,
    )

    assert dispatcher.dispatch_one() == DispatchOutcome.EMPTY

    publisher.publish.assert_not_called()


def test_invalid_event_marked_failed(
    database,
    pending_event,
) -> None:
    with (
        database.session() as session,
        session.begin(),
    ):
        record = session.get(
            OutboxEvent,
            pending_event,
        )

        record.event_type = "invalid.event"

    publisher = Mock()

    dispatcher = OutboxDispatcher(
        database,
        publisher,
    )

    assert dispatcher.dispatch_one() == DispatchOutcome.FAILED

    publisher.publish.assert_not_called()

    with database.session() as session:
        record = session.get(
            OutboxEvent,
            pending_event,
        )

        assert record.failed_at is not None

        assert record.last_error == "InvalidEventSchema"


@pytest.mark.parametrize(
    "max_attempts",
    [0, 11],
)
def test_invalid_maximum_attempts(
    database,
    max_attempts,
) -> None:
    with pytest.raises(ValueError):
        OutboxDispatcher(
            database,
            Mock(),
            max_attempts=max_attempts,
        )
