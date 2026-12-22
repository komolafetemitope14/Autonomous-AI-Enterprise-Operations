"""Tests for enterprise incident event schemas."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.app.schemas.events import (
    IncidentCreatedEvent,
    create_incident_created_event,
)


def valid_document() -> dict:
    """Return a valid serialized event."""

    event = create_incident_created_event(uuid4())

    return event.model_dump(mode="json")


def test_create_incident_event() -> None:
    incident_id = uuid4()

    event = create_incident_created_event(incident_id)

    assert event.payload.incident_id == incident_id
    assert event.event_type == "incident.created"
    assert event.event_version == "1.0"
    assert event.event_id.version == 4
    assert event.occurred_at.tzinfo is not None

    assert event.occurred_at <= datetime.now(UTC)


def test_event_serialization_round_trip() -> None:
    event = create_incident_created_event(uuid4())

    serialized = event.model_dump_json()

    restored = IncidentCreatedEvent.model_validate_json(serialized)

    assert restored == event


def test_events_have_unique_identifiers() -> None:
    incident_id = uuid4()

    first = create_incident_created_event(incident_id)

    second = create_incident_created_event(incident_id)

    assert first.event_id != second.event_id


@pytest.mark.parametrize(
    "field",
    [
        "event_id",
        "event_type",
        "event_version",
        "occurred_at",
        "payload",
    ],
)
def test_required_event_fields(field) -> None:
    document = valid_document()

    document.pop(field)

    with pytest.raises(ValidationError):
        IncidentCreatedEvent.model_validate(document)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("event_id", "invalid-uuid"),
        (
            "event_id",
            "00000000-0000-1000-8000-000000000000",
        ),
        ("event_type", "unknown.event"),
        ("event_version", "99.0"),
        ("occurred_at", "invalid-date"),
        (
            "occurred_at",
            "2026-12-21T10:00:00",
        ),
    ],
)
def test_invalid_event_fields(
    field,
    value,
) -> None:
    document = valid_document()

    document[field] = value

    with pytest.raises(ValidationError):
        IncidentCreatedEvent.model_validate(document)


def test_missing_incident_identifier() -> None:
    document = valid_document()

    document["payload"] = {}

    with pytest.raises(ValidationError):
        IncidentCreatedEvent.model_validate(document)


def test_invalid_incident_identifier() -> None:
    document = valid_document()

    document["payload"]["incident_id"] = "invalid-incident-id"

    with pytest.raises(ValidationError):
        IncidentCreatedEvent.model_validate(document)


def test_unexpected_event_field_rejected() -> None:
    document = valid_document()

    document["unexpected_field"] = "unexpected"

    with pytest.raises(ValidationError):
        IncidentCreatedEvent.model_validate(document)


def test_unexpected_payload_field_rejected() -> None:
    document = valid_document()

    document["payload"]["unexpected_field"] = "unexpected"

    with pytest.raises(ValidationError):
        IncidentCreatedEvent.model_validate(document)


def test_invalid_json_rejected() -> None:
    with pytest.raises(ValidationError):
        IncidentCreatedEvent.model_validate_json("invalid-json")
