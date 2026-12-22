"""Tests for persistent event reliability models."""

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.database import Base
from backend.app.models import (
    Incident,
    IncidentSeverity,
    IncidentStatus,
    OutboxEvent,
    ProcessedEvent,
)


@pytest.fixture
def session() -> Iterator[Session]:
    """Create an isolated database for model testing."""

    engine = create_engine("sqlite:///:memory:")

    try:
        with engine.begin() as connection:
            connection.execute(text("PRAGMA foreign_keys=ON"))

            Base.metadata.create_all(connection)

        with Session(engine) as database_session:
            yield database_session

    finally:
        engine.dispose()


@pytest.fixture
def incident_id(session: Session) -> UUID:
    """Create an existing incident."""

    identifier = uuid4()

    incident = Incident(
        id=identifier,
        title="Database unavailable",
        description="Synthetic database incident",
        severity=IncidentSeverity.CRITICAL,
        status=IncidentStatus.OPEN,
        affected_service="PostgreSQL",
        source="automated-test",
    )

    session.add(incident)

    session.commit()

    return identifier


def make_outbox(
    incident_id: UUID,
) -> OutboxEvent:
    """Create an unpublished outbox event."""

    return OutboxEvent(
        event_id=uuid4(),
        incident_id=incident_id,
        event_type="incident.created",
        event_version="1.0",
        occurred_at=datetime.now(UTC),
    )


def test_event_tables_registered() -> None:
    assert "outbox_events" in Base.metadata.tables

    assert "processed_events" in Base.metadata.tables


def test_outbox_event_persistence(
    session,
    incident_id,
) -> None:
    event = make_outbox(incident_id)

    identifier = event.event_id

    session.add(event)

    session.commit()

    session.expunge_all()

    restored = session.get(
        OutboxEvent,
        identifier,
    )

    assert restored is not None

    assert restored.incident_id == incident_id

    assert restored.attempt_count == 0

    assert restored.available_at is not None

    assert restored.published_at is None

    assert restored.failed_at is None


def test_processed_event_persistence(
    session,
    incident_id,
) -> None:
    identifier = uuid4()

    record = ProcessedEvent(
        event_id=identifier,
        incident_id=incident_id,
        event_type="incident.created",
        event_version="1.0",
    )

    session.add(record)

    session.commit()

    session.expunge_all()

    restored = session.get(
        ProcessedEvent,
        identifier,
    )

    assert restored is not None

    assert restored.incident_id == incident_id

    assert restored.processed_at is not None


def test_duplicate_creation_event_rejected(
    session,
    incident_id,
) -> None:
    session.add(make_outbox(incident_id))

    session.commit()

    session.add(make_outbox(incident_id))

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


def test_duplicate_processed_event_rejected(
    session,
    incident_id,
) -> None:
    identifier = uuid4()

    session.add(
        ProcessedEvent(
            event_id=identifier,
            incident_id=incident_id,
            event_type="incident.created",
            event_version="1.0",
        )
    )

    session.commit()

    session.expunge_all()

    session.add(
        ProcessedEvent(
            event_id=identifier,
            incident_id=incident_id,
            event_type="incident.created",
            event_version="1.0",
        )
    )

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


@pytest.mark.parametrize(
    "record_type",
    ["outbox", "processed"],
)
def test_missing_incident_rejected(
    session,
    record_type,
) -> None:
    missing_id = uuid4()

    if record_type == "outbox":
        record = make_outbox(missing_id)

    else:
        record = ProcessedEvent(
            event_id=uuid4(),
            incident_id=missing_id,
            event_type="incident.created",
            event_version="1.0",
        )

    session.add(record)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


def test_negative_attempt_count_rejected(
    session,
    incident_id,
) -> None:
    event = make_outbox(incident_id)

    event.attempt_count = -1

    session.add(event)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


def test_conflicting_terminal_states_rejected(
    session,
    incident_id,
) -> None:
    event = make_outbox(incident_id)

    event.published_at = datetime.now(UTC)

    event.failed_at = datetime.now(UTC)

    session.add(event)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


def test_outbox_transaction_rollback(
    session,
    incident_id,
) -> None:
    event = make_outbox(incident_id)

    identifier = event.event_id

    session.add(event)

    session.flush()

    session.rollback()

    assert (
        session.get(
            OutboxEvent,
            identifier,
        )
        is None
    )
