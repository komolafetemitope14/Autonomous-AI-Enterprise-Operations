"""Tests for incident repository and service operations."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import create_engine

from backend.app.core.database import Base, Database
from backend.app.models import (
    IncidentSeverity,
    IncidentStatus,
)
from backend.app.schemas.incident import IncidentCreate
from backend.app.services.incident import (
    IncidentNotFoundError,
    IncidentService,
    InvalidIncidentTransitionError,
)


@pytest.fixture
def database() -> Iterator[Database]:
    """Create an isolated test database."""

    engine = create_engine("sqlite:///:memory:")

    Base.metadata.create_all(engine)

    db = Database(engine)

    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def service(
    database: Database,
) -> Iterator[IncidentService]:
    """Create an incident service for testing."""

    with database.session() as session:
        yield IncidentService(session)


def incident_data(
    title: str = "Database unavailable",
    severity: IncidentSeverity = IncidentSeverity.CRITICAL,
    affected_service: str = "payment-database",
) -> IncidentCreate:
    """Generate synthetic incident information."""

    return IncidentCreate(
        title=title,
        description="Synthetic enterprise incident.",
        severity=severity,
        affected_service=affected_service,
        source="automated-test",
    )


def test_create_incident(
    database: Database,
    service: IncidentService,
) -> None:
    incident = service.create(incident_data())

    assert incident.id is not None
    assert incident.title == "Database unavailable"
    assert incident.severity == IncidentSeverity.CRITICAL
    assert incident.status == IncidentStatus.OPEN
    assert incident.resolved_at is None

    with database.session() as session:
        stored = IncidentService(session).get(incident.id)

        assert stored.id == incident.id
        assert stored.title == incident.title


def test_get_incident(
    service: IncidentService,
) -> None:
    incident = service.create(incident_data())

    retrieved = service.get(incident.id)

    assert retrieved.id == incident.id
    assert retrieved.title == incident.title


def test_get_missing_incident(
    service: IncidentService,
) -> None:
    with pytest.raises(IncidentNotFoundError):
        service.get(uuid4())


def test_empty_incident_list(
    service: IncidentService,
) -> None:
    result = service.list_incidents()

    assert result.total == 0
    assert result.items == []


def test_incident_filters(
    service: IncidentService,
) -> None:
    first = service.create(incident_data())

    second = service.create(
        incident_data(
            title="API unavailable",
            severity=IncidentSeverity.HIGH,
            affected_service="payment-api",
        )
    )

    service.update_status(
        first.id,
        IncidentStatus.ACKNOWLEDGED,
    )

    critical = service.list_incidents(
        severity=IncidentSeverity.CRITICAL,
    )

    assert critical.total == 1
    assert critical.items[0].id == first.id

    open_incidents = service.list_incidents(
        status=IncidentStatus.OPEN,
    )

    assert open_incidents.total == 1
    assert open_incidents.items[0].id == second.id

    affected = service.list_incidents(
        affected_service="payment-api",
    )

    assert affected.total == 1
    assert affected.items[0].id == second.id

    combined = service.list_incidents(
        severity=IncidentSeverity.CRITICAL,
        status=IncidentStatus.OPEN,
    )

    assert combined.total == 0


def test_incident_pagination(
    service: IncidentService,
) -> None:
    for index in range(5):
        service.create(
            incident_data(
                title=f"Incident {index}",
            )
        )

    complete = service.list_incidents()

    first_page = service.list_incidents(
        limit=2,
        offset=0,
    )

    second_page = service.list_incidents(
        limit=2,
        offset=2,
    )

    last_page = service.list_incidents(
        limit=2,
        offset=4,
    )

    assert first_page.total == 5
    assert second_page.total == 5
    assert last_page.total == 5

    assert len(first_page.items) == 2
    assert len(second_page.items) == 2
    assert len(last_page.items) == 1

    assert first_page.items + second_page.items + last_page.items == complete.items


@pytest.mark.parametrize(
    ("limit", "offset"),
    [
        (0, 0),
        (-1, 0),
        (101, 0),
        (20, -1),
    ],
)
def test_invalid_pagination(
    service: IncidentService,
    limit: int,
    offset: int,
) -> None:
    with pytest.raises(ValueError):
        service.list_incidents(
            limit=limit,
            offset=offset,
        )


def test_incident_lifecycle(
    service: IncidentService,
) -> None:
    incident = service.create(incident_data())

    for status in [
        IncidentStatus.ACKNOWLEDGED,
        IncidentStatus.INVESTIGATING,
        IncidentStatus.MITIGATED,
    ]:
        updated = service.update_status(
            incident.id,
            status,
        )

        assert updated.status == status
        assert updated.resolved_at is None

    resolved = service.update_status(
        incident.id,
        IncidentStatus.RESOLVED,
    )

    assert resolved.status == IncidentStatus.RESOLVED
    assert resolved.resolved_at is not None

    closed = service.update_status(
        incident.id,
        IncidentStatus.CLOSED,
    )

    assert closed.status == IncidentStatus.CLOSED
    assert closed.resolved_at == resolved.resolved_at


def test_direct_resolution(
    service: IncidentService,
) -> None:
    incident = service.create(incident_data())

    service.update_status(
        incident.id,
        IncidentStatus.ACKNOWLEDGED,
    )

    service.update_status(
        incident.id,
        IncidentStatus.INVESTIGATING,
    )

    resolved = service.update_status(
        incident.id,
        IncidentStatus.RESOLVED,
    )

    assert resolved.resolved_at is not None


def test_invalid_status_transition(
    service: IncidentService,
) -> None:
    incident = service.create(incident_data())

    with pytest.raises(InvalidIncidentTransitionError):
        service.update_status(
            incident.id,
            IncidentStatus.CLOSED,
        )

    unchanged = service.get(incident.id)

    assert unchanged.status == IncidentStatus.OPEN

    acknowledged = service.update_status(
        incident.id,
        IncidentStatus.ACKNOWLEDGED,
    )

    assert acknowledged.status == IncidentStatus.ACKNOWLEDGED


def test_repeated_status_update(
    service: IncidentService,
) -> None:
    incident = service.create(incident_data())

    updated = service.update_status(
        incident.id,
        IncidentStatus.OPEN,
    )

    assert updated == incident


def test_closed_incident_is_terminal(
    service: IncidentService,
) -> None:
    incident = service.create(incident_data())

    for status in [
        IncidentStatus.ACKNOWLEDGED,
        IncidentStatus.INVESTIGATING,
        IncidentStatus.RESOLVED,
        IncidentStatus.CLOSED,
    ]:
        service.update_status(
            incident.id,
            status,
        )

    with pytest.raises(InvalidIncidentTransitionError):
        service.update_status(
            incident.id,
            IncidentStatus.INVESTIGATING,
        )

    assert service.get(incident.id).status == IncidentStatus.CLOSED


def test_return_to_investigation(
    service: IncidentService,
) -> None:
    incident = service.create(incident_data())

    for status in [
        IncidentStatus.ACKNOWLEDGED,
        IncidentStatus.INVESTIGATING,
        IncidentStatus.MITIGATED,
    ]:
        service.update_status(
            incident.id,
            status,
        )

    updated = service.update_status(
        incident.id,
        IncidentStatus.INVESTIGATING,
    )

    assert updated.status == IncidentStatus.INVESTIGATING

    assert updated.resolved_at is None


def test_update_missing_incident(
    service: IncidentService,
) -> None:
    with pytest.raises(IncidentNotFoundError):
        service.update_status(
            uuid4(),
            IncidentStatus.ACKNOWLEDGED,
        )
