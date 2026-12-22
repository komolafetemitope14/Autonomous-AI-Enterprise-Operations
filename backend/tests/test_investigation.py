"""Tests for persistent incident investigation jobs."""

from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.database import Base, Database
from backend.app.messaging.dispatcher import OutboxDispatcher
from backend.app.messaging.processor import (
    ProcessingOutcome,
    TransactionalEventProcessor,
)
from backend.app.models import (
    Incident,
    IncidentStatus,
    InvestigationJob,
    InvestigationStatus,
    OutboxEvent,
    ProcessedEvent,
)
from backend.app.schemas.events import (
    IncidentCreatedEvent,
    create_incident_created_event,
)
from backend.app.schemas.incident import IncidentCreate
from backend.app.services.incident import IncidentService
from backend.app.services.investigation import (
    InvestigationSourceEventError,
    queue_investigation,
)


@pytest.fixture
def database() -> Iterator[Database]:
    """Create an isolated temporary database."""

    engine = create_engine("sqlite:///:memory:")

    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)

    database = Database(engine)

    try:
        yield database

    finally:
        database.close()


@pytest.fixture
def incident_event(
    database: Database,
) -> IncidentCreatedEvent:
    """Create an incident and its original outbox event."""

    with database.session() as session:
        incident = IncidentService(session).create(
            IncidentCreate(
                title="Database unavailable",
                description="Synthetic investigation test.",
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


def count_jobs(database: Database) -> int:
    """Return the number of investigation jobs."""

    with database.session() as session:
        return session.execute(
            select(func.count()).select_from(InvestigationJob)
        ).scalar_one()


def test_investigation_table_registered() -> None:

    assert "investigation_jobs" in Base.metadata.tables


def test_event_creates_investigation_job(
    database: Database,
    incident_event: IncidentCreatedEvent,
) -> None:

    processor = TransactionalEventProcessor(
        database,
        queue_investigation,
    )

    outcome = processor.process(incident_event)

    assert outcome == ProcessingOutcome.PROCESSED

    with database.session() as session:
        job = session.scalars(select(InvestigationJob)).one()

        receipt = session.get(
            ProcessedEvent,
            incident_event.event_id,
        )

        incident = session.get(
            Incident,
            incident_event.payload.incident_id,
        )

        assert job.incident_id == incident_event.payload.incident_id

        assert job.source_event_id == incident_event.event_id

        assert job.status == InvestigationStatus.PENDING

        assert job.created_at is not None

        assert receipt is not None

        assert incident is not None

        assert incident.status == IncidentStatus.OPEN


def test_duplicate_event_creates_only_one_job(
    database: Database,
    incident_event: IncidentCreatedEvent,
) -> None:

    processor = TransactionalEventProcessor(
        database,
        queue_investigation,
    )

    assert processor.process(incident_event) == ProcessingOutcome.PROCESSED

    assert processor.process(incident_event) == ProcessingOutcome.DUPLICATE

    assert count_jobs(database) == 1


def test_investigation_and_receipt_roll_back(
    database: Database,
    incident_event: IncidentCreatedEvent,
) -> None:

    def failing_handler(
        session: Session,
        event: IncidentCreatedEvent,
    ) -> None:

        queue_investigation(session, event)

        raise RuntimeError("Simulated investigation failure")

    processor = TransactionalEventProcessor(
        database,
        failing_handler,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated investigation failure",
    ):
        processor.process(incident_event)

    assert count_jobs(database) == 0

    with database.session() as session:
        assert (
            session.get(
                ProcessedEvent,
                incident_event.event_id,
            )
            is None
        )


def test_investigation_can_recover_after_failure(
    database: Database,
    incident_event: IncidentCreatedEvent,
) -> None:

    def failing_handler(
        session: Session,
        event: IncidentCreatedEvent,
    ) -> None:

        queue_investigation(session, event)

        raise RuntimeError("Temporary failure")

    failing_processor = TransactionalEventProcessor(
        database,
        failing_handler,
    )

    with pytest.raises(
        RuntimeError,
        match="Temporary failure",
    ):
        failing_processor.process(incident_event)

    processor = TransactionalEventProcessor(
        database,
        queue_investigation,
    )

    assert processor.process(incident_event) == ProcessingOutcome.PROCESSED

    assert count_jobs(database) == 1


def test_unregistered_event_is_rejected(
    database: Database,
    incident_event: IncidentCreatedEvent,
) -> None:

    unregistered_event = create_incident_created_event(
        incident_event.payload.incident_id
    )

    processor = TransactionalEventProcessor(
        database,
        queue_investigation,
    )

    with pytest.raises(InvestigationSourceEventError):
        processor.process(unregistered_event)

    assert count_jobs(database) == 0

    with database.session() as session:
        assert (
            session.get(
                ProcessedEvent,
                unregistered_event.event_id,
            )
            is None
        )


def test_investigation_requires_processing_receipt(
    database: Database,
    incident_event: IncidentCreatedEvent,
) -> None:

    with (
        pytest.raises(IntegrityError),
        database.session() as session,
        session.begin(),
    ):
        job = InvestigationJob(
            incident_id=incident_event.payload.incident_id,
            source_event_id=incident_event.event_id,
            status=InvestigationStatus.PENDING,
        )

        session.add(job)

        session.flush()

    assert count_jobs(database) == 0
