"""Tests for transactional duplicate event prevention."""

from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, select, text

from backend.app.core.database import Base, Database
from backend.app.messaging.dispatcher import (
    OutboxDispatcher,
)
from backend.app.messaging.processor import (
    ProcessingOutcome,
    TransactionalEventProcessor,
)
from backend.app.models import (
    Incident,
    IncidentSeverity,
    OutboxEvent,
    ProcessedEvent,
)
from backend.app.repositories.processed_event import (
    EventReceiptConflictError,
)
from backend.app.schemas.events import (
    IncidentCreatedPayload,
)
from backend.app.schemas.incident import IncidentCreate
from backend.app.services.incident import IncidentService


@pytest.fixture
def database() -> Iterator[Database]:
    """Create an isolated database."""

    engine = create_engine("sqlite:///:memory:")

    database = Database(engine)

    try:
        with engine.begin() as connection:
            connection.execute(text("PRAGMA foreign_keys=ON"))

            Base.metadata.create_all(connection)

        yield database

    finally:
        database.close()


def create_event(database):
    """Create an incident and restore its outbox event."""

    with database.session() as session:
        incident = IncidentService(session).create(
            IncidentCreate(
                title="Database unavailable",
                description="Synthetic processing test",
                severity=IncidentSeverity.CRITICAL,
                affected_service="PostgreSQL",
                source="automated-test",
            )
        )

        record = session.scalar(
            select(OutboxEvent).where(OutboxEvent.incident_id == incident.id)
        )

        assert record is not None

        return OutboxDispatcher.restore_event(record)


def handle_event(session, event):
    """Demonstrate a transactional database side effect."""

    incident = session.get(
        Incident,
        event.payload.incident_id,
    )

    assert incident is not None

    incident.description += " | processed"


def test_successful_processing(database) -> None:
    event = create_event(database)

    processor = TransactionalEventProcessor(
        database,
        handle_event,
    )

    assert processor.process(event) == ProcessingOutcome.PROCESSED

    with database.session() as session:
        incident = session.get(
            Incident,
            event.payload.incident_id,
        )

        receipt = session.get(
            ProcessedEvent,
            event.event_id,
        )

        assert incident.description.endswith(" | processed")

        assert receipt is not None

        assert receipt.incident_id == (event.payload.incident_id)


def test_duplicate_event_skips_processing(
    database,
) -> None:
    event = create_event(database)

    processor = TransactionalEventProcessor(
        database,
        handle_event,
    )

    assert processor.process(event) == ProcessingOutcome.PROCESSED

    assert processor.process(event) == ProcessingOutcome.DUPLICATE

    with database.session() as session:
        incident = session.get(
            Incident,
            event.payload.incident_id,
        )

        receipts = session.scalars(select(ProcessedEvent)).all()

        assert incident.description.count(" | processed") == 1

        assert len(receipts) == 1


def test_handler_failure_rolls_back_receipt_and_work(
    database,
) -> None:
    event = create_event(database)

    def failing_handler(session, received):
        handle_event(
            session,
            received,
        )

        session.flush()

        raise RuntimeError("Simulated processing failure")

    processor = TransactionalEventProcessor(
        database,
        failing_handler,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated processing failure",
    ):
        processor.process(event)

    with database.session() as session:
        receipt = session.get(
            ProcessedEvent,
            event.event_id,
        )

        incident = session.get(
            Incident,
            event.payload.incident_id,
        )

        assert receipt is None

        assert " | processed" not in (incident.description)

    retry_processor = TransactionalEventProcessor(
        database,
        handle_event,
    )

    assert retry_processor.process(event) == ProcessingOutcome.PROCESSED


def test_conflicting_event_identifier(
    database,
) -> None:
    first = create_event(database)

    second = create_event(database)

    processor = TransactionalEventProcessor(
        database,
        handle_event,
    )

    processor.process(first)

    conflicting_event = first.model_copy(
        update={
            "payload": IncidentCreatedPayload(
                incident_id=second.payload.incident_id,
            )
        }
    )

    with pytest.raises(EventReceiptConflictError):
        processor.process(conflicting_event)

    with database.session() as session:
        incident = session.get(
            Incident,
            second.payload.incident_id,
        )

        assert " | processed" not in (incident.description)


def test_distinct_events_processed_independently(
    database,
) -> None:
    first = create_event(database)

    second = create_event(database)

    processor = TransactionalEventProcessor(
        database,
        handle_event,
    )

    assert processor.process(first) == ProcessingOutcome.PROCESSED

    assert processor.process(second) == ProcessingOutcome.PROCESSED

    with database.session() as session:
        records = session.scalars(select(ProcessedEvent)).all()

        assert len(records) == 2


def test_processor_callable_interface(
    database,
) -> None:
    event = create_event(database)

    processor = TransactionalEventProcessor(
        database,
        handle_event,
    )

    assert processor(event) is None

    with database.session() as session:
        assert (
            session.get(
                ProcessedEvent,
                event.event_id,
            )
            is not None
        )
