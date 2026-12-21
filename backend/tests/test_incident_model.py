"""Tests for the incident database model."""

from collections.abc import Iterator
from uuid import UUID

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from backend.app.core.database import Base, Database
from backend.app.models import (
    Incident,
    IncidentSeverity,
    IncidentStatus,
)


@pytest.fixture
def database() -> Iterator[Database]:
    """Create an isolated temporary database."""

    engine = create_engine("sqlite:///:memory:")

    Base.metadata.create_all(engine)

    db = Database(engine)

    try:
        yield db
    finally:
        db.close()


def build_incident() -> Incident:
    """Create a synthetic test incident."""

    return Incident(
        title="Database unavailable",
        description="The database is not responding.",
        severity=IncidentSeverity.CRITICAL,
        affected_service="payment-database",
        source="prometheus",
    )


def test_incident_table_registered(
    database: Database,
) -> None:
    inspector = inspect(database.engine)

    assert "incidents" in inspector.get_table_names()


def test_create_incident(
    database: Database,
) -> None:
    with database.session() as session:
        incident = build_incident()

        session.add(incident)
        session.commit()
        session.refresh(incident)

        assert isinstance(incident.id, UUID)
        assert incident.status == IncidentStatus.OPEN
        assert incident.severity == IncidentSeverity.CRITICAL
        assert incident.created_at is not None
        assert incident.updated_at is not None
        assert incident.resolved_at is None


def test_incident_persistence(
    database: Database,
) -> None:
    with database.session() as session:
        incident = build_incident()

        session.add(incident)
        session.commit()

        incident_id = incident.id

    with database.session() as session:
        stored_incident = session.get(
            Incident,
            incident_id,
        )

        assert stored_incident is not None

        assert stored_incident.title == "Database unavailable"
        assert stored_incident.source == "prometheus"

        assert stored_incident.affected_service == "payment-database"


def test_invalid_severity_rejected(
    database: Database,
) -> None:
    with database.session() as session:
        session.add(build_incident())
        session.commit()

    with (
        pytest.raises(IntegrityError),
        database.session() as session,
    ):
        session.execute(text("UPDATE incidents SET severity = 'unsupported'"))
        session.commit()


def test_blank_title_rejected(
    database: Database,
) -> None:
    incident = build_incident()

    incident.title = "   "

    with (
        pytest.raises(IntegrityError),
        database.session() as session,
    ):
        session.add(incident)
        session.commit()
