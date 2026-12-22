"""Tests for infrastructure diagnostic evidence schemas."""

from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.app.schemas.diagnostics import (
    DiagnosticEvidence,
    DiagnosticStatus,
    DiagnosticTarget,
    DiagnosticToolName,
)


def make_evidence(**overrides: object) -> DiagnosticEvidence:
    """Create synthetic diagnostic evidence for testing."""

    data: dict[str, object] = {
        "tool": "postgresql.connectivity",
        "target": "postgresql",
        "status": "healthy",
        "summary": "Database connectivity check succeeded.",
        "duration_ms": 12.5,
        "metrics": {
            "connection_successful": True,
            "query_duration_ms": 2.5,
        },
    }

    data.update(overrides)

    return DiagnosticEvidence.model_validate(data)


def test_create_diagnostic_evidence() -> None:
    evidence = make_evidence()

    assert evidence.tool == (DiagnosticToolName.POSTGRESQL_CONNECTIVITY)

    assert evidence.target == DiagnosticTarget.POSTGRESQL
    assert evidence.status == DiagnosticStatus.HEALTHY
    assert evidence.evidence_id.version == 4
    assert evidence.duration_ms == 12.5

    assert evidence.metrics["connection_successful"] is True


def test_unique_evidence_identifiers() -> None:
    first = make_evidence()
    second = make_evidence()

    assert first.evidence_id != second.evidence_id


def test_timestamp_is_utc() -> None:
    evidence = make_evidence()

    assert evidence.observed_at.tzinfo is UTC


def test_timestamp_normalization() -> None:
    original = datetime(
        2026,
        12,
        22,
        11,
        0,
        tzinfo=timezone(timedelta(hours=1)),
    )

    evidence = make_evidence(observed_at=original)

    assert evidence.observed_at == datetime(
        2026,
        12,
        22,
        10,
        0,
        tzinfo=UTC,
    )

    assert evidence.observed_at.tzinfo is UTC


def test_evidence_serialization_round_trip() -> None:
    evidence = make_evidence()

    serialized = evidence.model_dump_json()

    restored = DiagnosticEvidence.model_validate_json(serialized)

    assert restored == evidence


def test_explicit_evidence_identifier() -> None:
    evidence_id = uuid4()

    evidence = make_evidence(evidence_id=evidence_id)

    assert evidence.evidence_id == evidence_id


def test_empty_metrics_allowed() -> None:
    evidence = make_evidence(metrics={})

    assert evidence.metrics == {}


def test_metric_value_types() -> None:
    evidence = make_evidence(
        metrics={
            "connected": True,
            "message_count": 5,
            "response_ms": 1.25,
        }
    )

    assert evidence.metrics["connected"] is True
    assert type(evidence.metrics["message_count"]) is int
    assert type(evidence.metrics["response_ms"]) is float


@pytest.mark.parametrize(
    "status",
    [
        "healthy",
        "degraded",
        "unavailable",
        "unknown",
    ],
)
def test_supported_statuses(status: str) -> None:
    evidence = make_evidence(status=status)

    assert evidence.status.value == status


@pytest.mark.parametrize(
    ("tool", "target"),
    [
        ("postgresql.connectivity", "postgresql"),
        ("rabbitmq.queue_health", "rabbitmq"),
        ("api.health", "api"),
    ],
)
def test_supported_tool_targets(
    tool: str,
    target: str,
) -> None:
    evidence = make_evidence(
        tool=tool,
        target=target,
    )

    assert evidence.tool.value == tool
    assert evidence.target.value == target


@pytest.mark.parametrize(
    "changes",
    [
        {"tool": "unknown.tool"},
        {"target": "unknown-service"},
        {"target": "rabbitmq"},
        {"status": "invalid-status"},
        {"summary": ""},
        {"summary": "   "},
        {"summary": "x" * 301},
        {"duration_ms": -1},
        {"duration_ms": "12.5"},
        {"duration_ms": float("inf")},
        {"duration_ms": float("nan")},
        {"observed_at": "2026-12-22T10:00:00"},
        {"observed_at": "invalid-timestamp"},
        {"evidence_id": "invalid-uuid"},
        {"evidence_id": ("00000000-0000-1000-8000-000000000000")},
        {"metrics": {"invalid metric": 1}},
        {"metrics": {"UPPERCASE": 1}},
        {"metrics": {"connection": "successful"}},
        {"metrics": {"count": {"nested": 1}}},
        {"metrics": {"duration": float("inf")}},
        {"metrics": {"duration": float("nan")}},
        {"metrics": {f"metric_{index}": index for index in range(21)}},
        {"unexpected_field": "unexpected"},
    ],
)
def test_invalid_evidence_rejected(
    changes: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        make_evidence(**changes)
