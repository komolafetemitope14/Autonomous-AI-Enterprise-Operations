"""Tests for atomic incident and outbox persistence."""

from collections.abc import Iterator
from unittest.mock import Mock

import pika
import pytest
from sqlalchemy import create_engine, select, text

from backend.app.core.database import Base, Database
from backend.app.models import (
    Incident,
    IncidentSeverity,
    IncidentStatus,
    OutboxEvent,
)
from backend.app.repositories.outbox import (
    OutboxRepository,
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


@pytest.fixture
def incident_data() -> IncidentCreate:
    """Provide a valid synthetic incident."""

    return IncidentCreate(
        title="Database unavailable",
        description="Synthetic database failure for testing.",
        severity=IncidentSeverity.CRITICAL,
        affected_service="PostgreSQL",
        source="automated-test",
    )


def test_incident_and_outbox_created(
    database,
    incident_data,
) -> None:
    with database.session() as session:
        service = IncidentService(session)

        incident = service.create(incident_data)

    with database.session() as session:
        stored = session.get(
            Incident,
            incident.id,
        )

        event = session.scalar(
            select(OutboxEvent).where(OutboxEvent.incident_id == incident.id)
        )

        assert stored is not None

        assert event is not None

        assert event.incident_id == incident.id

        assert event.event_id.version == 4

        assert event.event_type == "incident.created"

        assert event.event_version == "1.0"

        assert event.published_at is None

        assert event.attempt_count == 0


def test_outbox_failure_rolls_back_incident(
    database,
    incident_data,
    monkeypatch,
) -> None:
    original_enqueue = OutboxRepository.enqueue

    def failing_enqueue(repository, event):
        original_enqueue(repository, event)

        raise RuntimeError("Simulated outbox failure")

    monkeypatch.setattr(
        OutboxRepository,
        "enqueue",
        failing_enqueue,
    )

    with (
        database.session() as session,
        pytest.raises(
            RuntimeError,
            match="Simulated outbox failure",
        ),
    ):
        service = IncidentService(session)

        service.create(incident_data)

    with database.session() as session:
        assert session.scalar(select(Incident)) is None

        assert session.scalar(select(OutboxEvent)) is None


def test_commit_failure_rolls_back_both_records(
    database,
    incident_data,
    monkeypatch,
) -> None:
    with database.session() as session:
        monkeypatch.setattr(
            session,
            "commit",
            Mock(side_effect=RuntimeError("Simulated commit failure")),
        )

        with pytest.raises(
            RuntimeError,
            match="Simulated commit failure",
        ):
            IncidentService(session).create(incident_data)

    with database.session() as session:
        assert session.scalar(select(Incident)) is None

        assert session.scalar(select(OutboxEvent)) is None


def test_incident_creation_does_not_require_broker(
    database,
    incident_data,
    monkeypatch,
) -> None:
    unavailable_broker = Mock(side_effect=pika.exceptions.AMQPConnectionError())

    monkeypatch.setattr(
        pika,
        "Connection",
        unavailable_broker,
    )

    with database.session() as session:
        incident = IncidentService(session).create(incident_data)

        assert incident is not None

    unavailable_broker.assert_not_called()

    with database.session() as session:
        assert session.scalar(select(OutboxEvent)) is not None


def test_status_update_does_not_duplicate_event(
    database,
    incident_data,
) -> None:
    with database.session() as session:
        service = IncidentService(session)

        incident = service.create(incident_data)

        event = session.scalar(select(OutboxEvent))

        assert event is not None

        original_event_id = event.event_id

        service.update_status(
            incident.id,
            IncidentStatus.ACKNOWLEDGED,
        )

    with database.session() as session:
        events = session.scalars(select(OutboxEvent)).all()

        assert len(events) == 1

        assert events[0].event_id == original_event_id


def test_multiple_incidents_create_distinct_events(
    database,
    incident_data,
) -> None:
    with database.session() as session:
        service = IncidentService(session)

        first = service.create(incident_data)

        second = service.create(incident_data)

        assert first.id != second.id

    with database.session() as session:
        events = session.scalars(select(OutboxEvent)).all()

        assert len(events) == 2

        assert events[0].event_id != events[1].event_id

        assert {event.incident_id for event in events} == {
            first.id,
            second.id,
        }
