"""Tests for persistent consumer retry behavior."""

from collections.abc import Iterator
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pika
import pytest
from sqlalchemy import create_engine, select

from backend.app.core.database import Base, Database
from backend.app.messaging.consumer import (
    ConsumerOutcome,
    EventConsumer,
)
from backend.app.messaging.dispatcher import (
    OutboxDispatcher,
)
from backend.app.messaging.processor import (
    TransactionalEventProcessor,
)
from backend.app.messaging.retry_policy import (
    PersistentRetryPolicy,
    RetryDecision,
)
from backend.app.models import (
    ConsumerFailure,
    OutboxEvent,
)
from backend.app.schemas.events import (
    IncidentCreatedPayload,
    create_incident_created_event,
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
def clock():
    """Provide deterministic test time."""

    return Mock(
        return_value=datetime(
            2026,
            12,
            21,
            12,
            0,
            tzinfo=UTC,
        )
    )


def create_real_event(database):
    """Create an incident and its persistent event."""

    with database.session() as session:
        incident = IncidentService(session).create(
            IncidentCreate(
                title="Database unavailable",
                description="Synthetic retry test incident.",
                severity="critical",
                affected_service="PostgreSQL",
                source="automated-test",
            )
        )

        record = session.scalar(
            select(OutboxEvent).where(OutboxEvent.incident_id == incident.id)
        )

        assert record is not None

        return OutboxDispatcher.restore_event(record)


def make_consumer(event, handler, policy):
    """Create a consumer with a simulated broker."""

    channel = Mock()

    channel.basic_get.return_value = (
        SimpleNamespace(delivery_tag=1),
        pika.BasicProperties(
            content_type="application/json",
            content_encoding="utf-8",
            delivery_mode=2,
            message_id=str(event.event_id),
            type=event.event_type,
            headers={
                "event_version": event.event_version,
            },
        ),
        event.model_dump_json().encode("utf-8"),
    )

    broker = Mock()

    broker.channel.return_value = nullcontext(channel)

    return EventConsumer(
        broker,
        handler,
        policy,
    ), channel


def test_retry_wait_and_persistence(
    database,
    clock,
) -> None:
    event = create_incident_created_event(uuid4())

    policy = PersistentRetryPolicy(
        database,
        clock=clock,
    )

    assert policy.before_processing(event) == RetryDecision.PROCESS

    assert (
        policy.record_failure(
            event,
            RuntimeError("Synthetic failure"),
        )
        == RetryDecision.DEFER
    )

    restarted_policy = PersistentRetryPolicy(
        database,
        clock=clock,
    )

    assert restarted_policy.before_processing(event) == RetryDecision.DEFER

    clock.return_value += timedelta(seconds=5)

    assert restarted_policy.before_processing(event) == RetryDecision.PROCESS

    with database.session() as session:
        record = session.get(
            ConsumerFailure,
            event.event_id,
        )

        assert record.failure_count == 1

        assert record.last_error_code == "RuntimeError"


def test_retry_limit(
    database,
    clock,
) -> None:
    event = create_incident_created_event(uuid4())

    policy = PersistentRetryPolicy(
        database,
        clock=clock,
    )

    for expected in [
        RetryDecision.DEFER,
        RetryDecision.DEFER,
        RetryDecision.REJECT,
    ]:
        assert (
            policy.record_failure(
                event,
                RuntimeError(),
            )
            == expected
        )

        clock.return_value += timedelta(seconds=60)

    assert policy.before_processing(event) == RetryDecision.REJECT

    with database.session() as session:
        record = session.get(
            ConsumerFailure,
            event.event_id,
        )

        assert record.failure_count == 3

        assert record.exhausted_at is not None

        assert record.next_attempt_at is None


def test_conflicting_event_details_rejected(
    database,
    clock,
) -> None:
    event = create_incident_created_event(uuid4())

    policy = PersistentRetryPolicy(
        database,
        clock=clock,
    )

    policy.record_failure(
        event,
        RuntimeError(),
    )

    conflicting_event = event.model_copy(
        update={
            "payload": IncidentCreatedPayload(
                incident_id=uuid4(),
            )
        }
    )

    assert policy.before_processing(conflicting_event) == RetryDecision.REJECT


def test_successful_receipt_overrides_failure(
    database,
    clock,
) -> None:
    event = create_real_event(database)

    policy = PersistentRetryPolicy(
        database,
        clock=clock,
    )

    policy.record_failure(
        event,
        RuntimeError(),
    )

    processor = TransactionalEventProcessor(
        database,
        Mock(),
    )

    processor.process(event)

    assert policy.before_processing(event) == RetryDecision.COMPLETED


def test_consumer_schedules_and_defers(
    database,
    clock,
) -> None:
    event = create_incident_created_event(uuid4())

    policy = PersistentRetryPolicy(
        database,
        clock=clock,
    )

    handler = Mock(side_effect=RuntimeError("Temporary failure"))

    consumer, channel = make_consumer(
        event,
        handler,
        policy,
    )

    assert consumer.consume_one() == ConsumerOutcome.RETRY_SCHEDULED

    assert consumer.consume_one() == ConsumerOutcome.DEFERRED

    handler.assert_called_once()

    assert channel.basic_nack.call_count == 2

    channel.basic_ack.assert_not_called()


def test_consumer_exhaustion_rejects(
    database,
    clock,
) -> None:
    event = create_incident_created_event(uuid4())

    policy = PersistentRetryPolicy(
        database,
        max_failures=1,
        clock=clock,
    )

    handler = Mock(side_effect=RuntimeError("Permanent failure"))

    consumer, channel = make_consumer(
        event,
        handler,
        policy,
    )

    assert consumer.consume_one() == ConsumerOutcome.REJECTED

    assert consumer.consume_one() == ConsumerOutcome.REJECTED

    handler.assert_called_once()

    assert channel.basic_reject.call_count == 2

    channel.basic_ack.assert_not_called()

    channel.basic_nack.assert_not_called()


def test_consumer_duplicate_acknowledges(
    database,
    clock,
) -> None:
    event = create_real_event(database)

    processor = TransactionalEventProcessor(
        database,
        Mock(),
    )

    processor.process(event)

    policy = PersistentRetryPolicy(
        database,
        clock=clock,
    )

    handler = Mock()

    consumer, channel = make_consumer(
        event,
        handler,
        policy,
    )

    assert consumer.consume_one() == ConsumerOutcome.DUPLICATE

    handler.assert_not_called()

    channel.basic_ack.assert_called_once_with(delivery_tag=1)


def test_retry_policy_failure_leaves_message_unacknowledged():
    event = create_incident_created_event(uuid4())

    policy = Mock()

    policy.before_processing.return_value = RetryDecision.PROCESS

    policy.record_failure.side_effect = RuntimeError("Failure tracking unavailable")

    handler = Mock(side_effect=RuntimeError("Processing failure"))

    consumer, channel = make_consumer(
        event,
        handler,
        policy,
    )

    with pytest.raises(
        RuntimeError,
        match="Failure tracking unavailable",
    ):
        consumer.consume_one()

    channel.basic_ack.assert_not_called()

    channel.basic_nack.assert_not_called()

    channel.basic_reject.assert_not_called()
