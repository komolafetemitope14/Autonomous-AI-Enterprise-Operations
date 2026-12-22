"""Tests for controlled API health diagnostics."""

from http.client import HTTPException
from unittest.mock import MagicMock

import pytest

from backend.app.diagnostics.api_health import (
    MAX_RESPONSE_BYTES,
    check_api_health,
)
from backend.app.diagnostics.registry import DiagnosticRegistry
from backend.app.schemas.diagnostics import (
    DiagnosticStatus,
    DiagnosticTarget,
    DiagnosticToolName,
)


@pytest.fixture
def http_mock(monkeypatch):
    """Replace the HTTP connection with a controlled mock."""

    factory = MagicMock()

    connection = factory.return_value

    response = connection.getresponse.return_value

    response.status = 200

    response.read.return_value = b'{"status":"healthy"}'

    monkeypatch.setattr(
        "backend.app.diagnostics.api_health.HTTPConnection",
        factory,
    )

    return factory, connection, response


def test_successful_api_health_check(
    http_mock,
) -> None:
    evidence = check_api_health()

    assert evidence.status == DiagnosticStatus.HEALTHY

    assert evidence.target == DiagnosticTarget.API

    assert evidence.tool == DiagnosticToolName.API_HEALTH

    assert evidence.metrics == {
        "http_response_received": True,
        "http_status_code": 200,
        "health_payload_valid": True,
    }

    assert evidence.duration_ms >= 0


def test_only_approved_http_request(
    http_mock,
) -> None:
    factory, connection, response = http_mock

    check_api_health()

    factory.assert_called_once_with(
        "127.0.0.1",
        8010,
        timeout=3,
    )

    connection.request.assert_called_once_with(
        "GET",
        "/health",
        headers={
            "Accept": "application/json",
            "Connection": "close",
        },
    )

    response.read.assert_called_once_with(MAX_RESPONSE_BYTES + 1)


def test_http_resources_closed(
    http_mock,
) -> None:
    _, connection, response = http_mock

    check_api_health()

    response.close.assert_called_once()

    connection.close.assert_called_once()


@pytest.mark.parametrize(
    ("status_code", "expected_status"),
    [
        (500, DiagnosticStatus.DEGRADED),
        (503, DiagnosticStatus.DEGRADED),
        (302, DiagnosticStatus.UNKNOWN),
        (404, DiagnosticStatus.UNKNOWN),
        (401, DiagnosticStatus.UNKNOWN),
    ],
)
def test_unexpected_http_status(
    http_mock,
    status_code,
    expected_status,
) -> None:
    _, connection, response = http_mock

    response.status = status_code

    evidence = check_api_health()

    assert evidence.status == expected_status

    assert evidence.metrics["http_status_code"] == status_code

    response.read.assert_not_called()

    assert connection.request.call_count == 1


@pytest.mark.parametrize(
    "body",
    [
        b"{",
        b"\xff",
        b"[]",
        b'{"status":"unexpected"}',
    ],
)
def test_invalid_health_payload(
    http_mock,
    body,
) -> None:
    _, _, response = http_mock

    response.read.return_value = body

    evidence = check_api_health()

    assert evidence.status == DiagnosticStatus.UNKNOWN

    assert evidence.metrics["health_payload_valid"] is False


@pytest.mark.parametrize(
    "body",
    [
        b'{"status":"unhealthy"}',
        b'{"status":"degraded"}',
    ],
)
def test_api_reports_degraded_health(
    http_mock,
    body,
) -> None:
    _, _, response = http_mock

    response.read.return_value = body

    evidence = check_api_health()

    assert evidence.status == DiagnosticStatus.DEGRADED

    assert evidence.metrics["health_payload_valid"] is True


def test_oversized_health_response(
    http_mock,
) -> None:
    _, _, response = http_mock

    response.read.return_value = b"x" * (MAX_RESPONSE_BYTES + 1)

    evidence = check_api_health()

    assert evidence.status == DiagnosticStatus.UNKNOWN

    assert evidence.metrics["health_payload_valid"] is False


def test_api_connection_refused(
    http_mock,
) -> None:
    _, connection, _ = http_mock

    connection.request.side_effect = ConnectionRefusedError(
        "Synthetic sensitive connection information"
    )

    evidence = check_api_health()

    assert evidence.status == DiagnosticStatus.UNAVAILABLE

    assert evidence.metrics["http_response_received"] is False

    assert "sensitive" not in evidence.model_dump_json()

    connection.close.assert_called_once()


def test_api_connection_timeout(
    http_mock,
) -> None:
    _, connection, _ = http_mock

    connection.request.side_effect = TimeoutError("Synthetic connection timeout")

    evidence = check_api_health()

    assert evidence.status == DiagnosticStatus.UNAVAILABLE


def test_http_protocol_error(
    http_mock,
) -> None:
    _, connection, _ = http_mock

    connection.getresponse.side_effect = HTTPException(
        "Synthetic HTTP protocol failure"
    )

    evidence = check_api_health()

    assert evidence.status == DiagnosticStatus.UNAVAILABLE


def test_health_response_read_timeout(
    http_mock,
) -> None:
    _, _, response = http_mock

    response.read.side_effect = TimeoutError("Synthetic response timeout")

    evidence = check_api_health()

    assert evidence.status == DiagnosticStatus.DEGRADED

    assert evidence.metrics["http_response_received"] is True


def test_api_registry_integration(
    http_mock,
) -> None:
    registry = DiagnosticRegistry()

    registry.register(
        DiagnosticToolName.API_HEALTH,
        check_api_health,
    )

    evidence = registry.execute("api.health")

    assert evidence.status == DiagnosticStatus.HEALTHY
