"""Read only health diagnostics for the local FastAPI service."""

import json
from contextlib import closing
from http.client import (
    HTTPConnection,
    HTTPException,
    HTTPResponse,
)
from time import perf_counter

from backend.app.schemas.diagnostics import (
    DiagnosticEvidence,
    DiagnosticStatus,
    DiagnosticTarget,
    DiagnosticToolName,
)

API_HOST = "127.0.0.1"
API_PORT = 8010
API_HEALTH_PATH = "/health"

HTTP_TIMEOUT_SECONDS = 3

MAX_RESPONSE_BYTES = 4096


def _evaluate_response(
    response: HTTPResponse,
    metrics: dict[str, int | bool],
) -> tuple[DiagnosticStatus, str]:
    """Evaluate the health endpoint response."""

    metrics["http_response_received"] = True
    metrics["http_status_code"] = response.status

    if 500 <= response.status <= 599:
        return (
            DiagnosticStatus.DEGRADED,
            "The API returned a server error.",
        )

    if response.status != 200:
        return (
            DiagnosticStatus.UNKNOWN,
            "The health endpoint returned an unexpected HTTP status.",
        )

    metrics["health_payload_valid"] = False

    raw_body = response.read(MAX_RESPONSE_BYTES + 1)

    if len(raw_body) > MAX_RESPONSE_BYTES:
        return (
            DiagnosticStatus.UNKNOWN,
            "The health endpoint response exceeded the permitted size.",
        )

    try:
        payload = json.loads(raw_body)

    except (
        json.JSONDecodeError,
        UnicodeDecodeError,
    ):
        return (
            DiagnosticStatus.UNKNOWN,
            "The health endpoint returned invalid JSON.",
        )

    if not isinstance(payload, dict):
        return (
            DiagnosticStatus.UNKNOWN,
            "The health endpoint returned an unexpected response structure.",
        )

    reported_status = payload.get("status")

    if reported_status == "healthy":
        metrics["health_payload_valid"] = True

        return (
            DiagnosticStatus.HEALTHY,
            "The API is reachable and reports healthy.",
        )

    if reported_status in (
        "unhealthy",
        "degraded",
    ):
        metrics["health_payload_valid"] = True

        return (
            DiagnosticStatus.DEGRADED,
            "The API reports an unhealthy or degraded condition.",
        )

    return (
        DiagnosticStatus.UNKNOWN,
        "The health endpoint returned an unsupported health status.",
    )


def check_api_health() -> DiagnosticEvidence:
    """Execute a controlled HTTP health check."""

    started_at = perf_counter()

    metrics: dict[str, int | bool] = {
        "http_response_received": False,
    }

    try:
        with closing(
            HTTPConnection(
                API_HOST,
                API_PORT,
                timeout=HTTP_TIMEOUT_SECONDS,
            )
        ) as connection:
            connection.request(
                "GET",
                API_HEALTH_PATH,
                headers={
                    "Accept": "application/json",
                    "Connection": "close",
                },
            )

            with closing(connection.getresponse()) as response:
                status, summary = _evaluate_response(
                    response,
                    metrics,
                )

    except (OSError, HTTPException):
        if metrics["http_response_received"]:
            status = DiagnosticStatus.DEGRADED

            summary = "The API responded but the health check could not be completed."

        else:
            status = DiagnosticStatus.UNAVAILABLE

            summary = "An HTTP response could not be received from the API."

    return DiagnosticEvidence(
        tool=DiagnosticToolName.API_HEALTH,
        target=DiagnosticTarget.API,
        status=status,
        summary=summary,
        duration_ms=round(
            (perf_counter() - started_at) * 1000,
            3,
        ),
        metrics=metrics,
    )
