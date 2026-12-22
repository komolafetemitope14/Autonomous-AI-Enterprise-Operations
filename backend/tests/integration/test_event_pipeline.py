"""Integration tests for the PostgreSQL and RabbitMQ event pipeline."""

import os
import subprocess
import sys
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.core.messaging import RabbitMQ, RabbitMQSettings
from backend.app.core.topology import (
    DEAD_LETTER_QUEUE,
    initialize_topology,
)
from backend.app.main import create_app
from backend.app.messaging.consumer import (
    ConsumerOutcome,
    EventConsumer,
)
from backend.app.messaging.dispatcher import (
    DispatchOutcome,
    OutboxDispatcher,
)
from backend.app.messaging.processor import TransactionalEventProcessor
from backend.app.messaging.publisher import EventPublisher
from backend.app.messaging.retry_policy import PersistentRetryPolicy
from backend.app.models import (
    ConsumerFailure,
    Incident,
    IncidentStatus,
    InvestigationJob,
    InvestigationStatus,
    OutboxEvent,
    ProcessedEvent,
)
from backend.app.schemas.events import IncidentCreatedEvent
from backend.app.services.investigation import queue_investigation

pytestmark = pytest.mark.skipif(
    os.getenv("AO_RUN_EVENT_TESTS") != "1",
    reason="Live event integration tests are opt-in.",
)


@pytest.fixture
def runtime():
    """Connect to an isolated database and RabbitMQ virtual host."""

    test_name = os.getenv("AO_DB_NAME", "")

    settings = Settings(environment="test")

    rabbit_settings = RabbitMQSettings()

    assert test_name.startswith("ao_pipeline_test_")

    assert settings.db_name == test_name

    assert rabbit_settings.vhost == test_name

    assert settings.db_host in {
        "127.0.0.1",
        "localhost",
    }

    assert rabbit_settings.host in {
        "127.0.0.1",
        "localhost",
    }

    database = Database.from_settings(settings)

    broker = RabbitMQ(rabbit_settings)

    try:
        with database.session() as session:
            actual_database = session.execute(
                text("SELECT current_database()")
            ).scalar_one()

            assert actual_database == test_name

            incident_count = session.execute(
                select(func.count()).select_from(Incident)
            ).scalar_one()

            assert incident_count == 0

        initialize_topology(broker)

        yield database, broker

    finally:
        database.close()


@pytest.fixture
def client(runtime):
    """Create an API client backed by the isolated database."""

    database, _ = runtime

    application = create_app(
        Settings(environment="test"),
        database=database,
    )

    with TestClient(application) as test_client:
        yield test_client


def create_event(database, client, title):
    """Create an incident and retrieve its original outbox event."""

    response = client.post(
        "/api/v1/incidents",
        json={
            "title": title,
            "description": "Synthetic event integration test.",
            "severity": "critical",
            "affected_service": "PostgreSQL",
            "source": "event-integration-test",
        },
    )

    assert response.status_code == 201, response.text

    incident_id = UUID(response.json()["id"])

    with database.session() as session:
        record = session.scalars(
            select(OutboxEvent).where(OutboxEvent.incident_id == incident_id)
        ).one()

        assert record.published_at is None

        return OutboxDispatcher.restore_event(record)


def verify_investigation(database, event):
    """Verify the investigation and its processing evidence."""

    with database.session() as session:
        job = session.scalars(
            select(InvestigationJob).where(
                InvestigationJob.incident_id == event.payload.incident_id
            )
        ).one()

        incident = session.get(
            Incident,
            event.payload.incident_id,
        )

        receipt = session.get(
            ProcessedEvent,
            event.event_id,
        )

        outbox = session.get(
            OutboxEvent,
            event.event_id,
        )

        assert job.status == InvestigationStatus.PENDING

        assert job.source_event_id == event.event_id

        assert incident.status == IncidentStatus.OPEN

        assert receipt is not None

        assert outbox.published_at is not None

        return job.id


def wait_for_event(consumer):
    """Wait for a message without busy looping."""

    deadline = monotonic() + 10

    while monotonic() < deadline:
        outcome = consumer.consume_one()

        if outcome != ConsumerOutcome.EMPTY:
            return outcome

        sleep(0.1)

    raise AssertionError("Timed out waiting for an event.")


def test_event_pipeline_and_duplicate_delivery(
    runtime,
    client,
):
    """Verify publication, investigation creation and idempotency."""

    database, broker = runtime

    event = create_event(
        database,
        client,
        "Event pipeline integration test",
    )

    publisher = EventPublisher(broker)

    dispatcher = OutboxDispatcher(database, publisher)

    processor = TransactionalEventProcessor(
        database,
        queue_investigation,
    )

    consumer = EventConsumer(
        broker,
        processor,
        retry_policy=PersistentRetryPolicy(database),
    )

    assert dispatcher.dispatch_one() == DispatchOutcome.PUBLISHED

    assert wait_for_event(consumer) == ConsumerOutcome.PROCESSED

    original_job_id = verify_investigation(
        database,
        event,
    )

    publisher.publish(event)

    assert wait_for_event(consumer) == ConsumerOutcome.DUPLICATE

    assert verify_investigation(database, event) == original_job_id

    assert dispatcher.dispatch_one() == DispatchOutcome.EMPTY


def verify_failure(
    database,
    event,
    clock,
    count,
    delay=None,
):
    """Verify persistent retry information and rollback."""

    with database.session() as session:
        failure = session.get(
            ConsumerFailure,
            event.event_id,
        )

        assert failure is not None

        assert failure.failure_count == count

        assert failure.last_error_code == "RuntimeError"

        assert (
            session.get(
                ProcessedEvent,
                event.event_id,
            )
            is None
        )

        incident = session.get(
            Incident,
            event.payload.incident_id,
        )

        assert "failed modification" not in incident.description

        if delay is None:
            assert failure.exhausted_at is not None

            assert failure.next_attempt_at is None

        else:
            assert failure.exhausted_at is None

            assert failure.next_attempt_at == (
                clock.return_value + timedelta(seconds=delay)
            )


def verify_dead_letter(broker, event):
    """Verify the exhausted event reaches the dead letter queue."""

    deadline = monotonic() + 10

    while monotonic() < deadline:
        with broker.channel() as channel:
            method, properties, body = channel.basic_get(
                queue=DEAD_LETTER_QUEUE,
                auto_ack=False,
            )

            if method is not None:
                restored = IncidentCreatedEvent.model_validate_json(body)

                assert restored == event

                assert properties.message_id == str(event.event_id)

                channel.basic_ack(delivery_tag=method.delivery_tag)

                return

        sleep(0.1)

    raise AssertionError("Dead letter message not received.")


def test_persistent_retries_dead_letter_and_recovery(
    runtime,
    client,
):
    """Verify failure handling using the real database and broker."""

    database, broker = runtime

    publisher = EventPublisher(broker)

    dispatcher = OutboxDispatcher(
        database,
        publisher,
    )

    clock = Mock(return_value=datetime.now(UTC))

    attempts = []

    def failing_handler(session, event):

        attempts.append(event.event_id)

        incident = session.get(
            Incident,
            event.payload.incident_id,
        )

        incident.description += " | failed modification"

        session.flush()

        raise RuntimeError("Synthetic processing failure")

    event = create_event(
        database,
        client,
        "Persistent failure integration test",
    )

    assert dispatcher.dispatch_one() == DispatchOutcome.PUBLISHED

    processor = TransactionalEventProcessor(
        database,
        failing_handler,
    )

    consumer = EventConsumer(
        broker,
        processor,
        retry_policy=PersistentRetryPolicy(
            database,
            clock=clock,
        ),
    )

    assert wait_for_event(consumer) == ConsumerOutcome.RETRY_SCHEDULED

    verify_failure(
        database,
        event,
        clock,
        count=1,
        delay=5,
    )

    assert wait_for_event(consumer) == ConsumerOutcome.DEFERRED

    assert len(attempts) == 1

    consumer = EventConsumer(
        broker,
        processor,
        retry_policy=PersistentRetryPolicy(
            database,
            clock=clock,
        ),
    )

    assert wait_for_event(consumer) == ConsumerOutcome.DEFERRED

    clock.return_value += timedelta(seconds=5)

    assert wait_for_event(consumer) == ConsumerOutcome.RETRY_SCHEDULED

    verify_failure(
        database,
        event,
        clock,
        count=2,
        delay=10,
    )

    clock.return_value += timedelta(seconds=10)

    assert wait_for_event(consumer) == ConsumerOutcome.REJECTED

    verify_failure(
        database,
        event,
        clock,
        count=3,
    )

    assert len(attempts) == 3

    verify_dead_letter(broker, event)

    recovery_event = create_event(
        database,
        client,
        "Temporary failure integration test",
    )

    assert dispatcher.dispatch_one() == DispatchOutcome.PUBLISHED

    recovery_attempts = []

    def recoverable_handler(session, event):

        recovery_attempts.append(event.event_id)

        if len(recovery_attempts) == 1:
            raise RuntimeError("Synthetic temporary failure")

        queue_investigation(session, event)

    recovery_consumer = EventConsumer(
        broker,
        TransactionalEventProcessor(
            database,
            recoverable_handler,
        ),
        retry_policy=PersistentRetryPolicy(
            database,
            clock=clock,
        ),
    )

    assert wait_for_event(recovery_consumer) == ConsumerOutcome.RETRY_SCHEDULED

    verify_failure(
        database,
        recovery_event,
        clock,
        count=1,
        delay=5,
    )

    clock.return_value += timedelta(seconds=5)

    assert wait_for_event(recovery_consumer) == ConsumerOutcome.PROCESSED

    original_job_id = verify_investigation(
        database,
        recovery_event,
    )

    publisher.publish(recovery_event)

    assert wait_for_event(recovery_consumer) == ConsumerOutcome.DUPLICATE

    assert len(recovery_attempts) == 2

    assert verify_investigation(database, recovery_event) == original_job_id


@contextmanager
def running_worker(role, log_directory):
    """Start and safely stop an isolated background worker."""

    log_path = log_directory / (f"{role}-{uuid4().hex}.log")

    with (
        log_path.open("w", encoding="utf-8") as log,
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "backend.app.messaging.worker",
                role,
                "--poll-seconds",
                "0.5",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        ) as process,
    ):
        try:
            yield process

        finally:
            if process.poll() is None:
                process.terminate()

            try:
                exit_code = process.wait(timeout=30)

            except subprocess.TimeoutExpired:
                process.kill()

                process.wait()

                raise AssertionError(f"{role} did not shut down gracefully.") from None

            assert exit_code == 0, f"{role} exited with code {exit_code}"


def wait_until(check, processes):
    """Wait for an asynchronous database operation."""

    deadline = monotonic() + 30

    while monotonic() < deadline:
        for process in processes:
            assert process.poll() is None, "Background worker exited unexpectedly."

        if check():
            return

        sleep(0.2)

    raise AssertionError("Background processing timed out.")


def event_published(database, event):

    with database.session() as session:
        record = session.get(
            OutboxEvent,
            event.event_id,
        )

        return record is not None and record.published_at is not None


def investigation_created(database, event):

    with database.session() as session:
        job = session.scalar(
            select(InvestigationJob).where(
                InvestigationJob.source_event_id == event.event_id
            )
        )

        return job is not None


def test_background_worker_restart(
    runtime,
    client,
    tmp_path,
):
    """Verify independent workers and recovery after restart."""

    database, _ = runtime

    first_event = create_event(
        database,
        client,
        "Background worker integration test",
    )

    with running_worker(
        "dispatcher",
        tmp_path,
    ) as dispatcher:
        wait_until(
            lambda: event_published(database, first_event),
            [dispatcher],
        )

        assert not investigation_created(
            database,
            first_event,
        )

        with running_worker(
            "consumer",
            tmp_path,
        ) as consumer:
            wait_until(
                lambda: investigation_created(
                    database,
                    first_event,
                ),
                [dispatcher, consumer],
            )

            verify_investigation(
                database,
                first_event,
            )

        second_event = create_event(
            database,
            client,
            "Consumer restart integration test",
        )

        wait_until(
            lambda: event_published(database, second_event),
            [dispatcher],
        )

        assert not investigation_created(
            database,
            second_event,
        )

        with running_worker(
            "consumer",
            tmp_path,
        ) as consumer:
            wait_until(
                lambda: investigation_created(
                    database,
                    second_event,
                ),
                [dispatcher, consumer],
            )

            verify_investigation(
                database,
                second_event,
            )

    with database.session() as session:
        jobs = session.scalars(select(InvestigationJob)).all()

        receipts = session.scalars(select(ProcessedEvent)).all()

        assert len(jobs) == 2

        assert len(receipts) == 2
