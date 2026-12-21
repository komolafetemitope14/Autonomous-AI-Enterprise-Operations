"""Tests for incident request and response schemas."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.app.models import (
    Incident,
    IncidentSeverity,
    IncidentStatus,
)
from backend.app.schemas import (
    IncidentCreate,
    IncidentListResponse,
    IncidentResponse,
    IncidentStatusUpdate,
)


@pytest.fixture
def valid_payload() -> dict[str, str]:
    """Provide a valid synthetic incident request."""

    return {
        "title": "Database unavailable",
        "description": "The database is not responding.",
        "severity": "critical",
        "affected_service": "payment-database",
        "source": "prometheus",
    }


@pytest.fixture
def incident_record() -> Incident:
    """Provide a synthetic incident model."""

    timestamp = datetime.now(UTC)

    return Incident(
        id=uuid4(),
        title="Database unavailable",
        description="The database is not responding.",
        severity=IncidentSeverity.CRITICAL,
        status=IncidentStatus.OPEN,
        affected_service="payment-database",
        source="prometheus",
        created_at=timestamp,
        updated_at=timestamp,
        resolved_at=None,
    )


def test_valid_incident_create(
    valid_payload: dict[str, str],
) -> None:
    incident = IncidentCreate.model_validate(valid_payload)

    assert incident.title == "Database unavailable"
    assert incident.severity == IncidentSeverity.CRITICAL
    assert incident.affected_service == "payment-database"


def test_incident_whitespace_removed(
    valid_payload: dict[str, str],
) -> None:
    valid_payload["title"] = "  Database unavailable  "

    incident = IncidentCreate.model_validate(valid_payload)

    assert incident.title == "Database unavailable"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", "   "),
        ("title", "a" * 201),
        ("description", "   "),
        ("description", "a" * 10001),
        ("severity", "unsupported"),
        ("affected_service", "   "),
        ("affected_service", "a" * 201),
        ("source", "   "),
        ("source", "a" * 101),
        ("id", "unauthorized-id"),
        ("status", "resolved"),
    ],
)
def test_invalid_incident_fields(
    valid_payload: dict[str, str],
    field: str,
    value: str,
) -> None:
    payload = valid_payload | {field: value}

    with pytest.raises(ValidationError):
        IncidentCreate.model_validate(payload)


def test_required_incident_field(
    valid_payload: dict[str, str],
) -> None:
    del valid_payload["title"]

    with pytest.raises(ValidationError):
        IncidentCreate.model_validate(valid_payload)


def test_valid_status_update() -> None:
    update = IncidentStatusUpdate(
        status=IncidentStatus.INVESTIGATING,
    )

    assert update.status == IncidentStatus.INVESTIGATING


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "unsupported"},
        {
            "status": "resolved",
            "title": "Unexpected update",
        },
    ],
)
def test_invalid_status_update(
    payload: dict[str, str],
) -> None:
    with pytest.raises(ValidationError):
        IncidentStatusUpdate.model_validate(payload)


def test_incident_response(
    incident_record: Incident,
) -> None:
    response = IncidentResponse.model_validate(incident_record)

    assert response.id == incident_record.id
    assert response.status == IncidentStatus.OPEN
    assert response.resolved_at is None

    serialized = response.model_dump(mode="json")

    assert serialized["id"] == str(incident_record.id)
    assert serialized["severity"] == "critical"
    assert serialized["status"] == "open"


def test_incident_list_response(
    incident_record: Incident,
) -> None:
    response = IncidentResponse.model_validate(incident_record)

    result = IncidentListResponse(
        items=[response],
        total=1,
        limit=20,
        offset=0,
    )

    assert result.total == 1
    assert len(result.items) == 1
    assert result.limit == 20
    assert result.offset == 0
