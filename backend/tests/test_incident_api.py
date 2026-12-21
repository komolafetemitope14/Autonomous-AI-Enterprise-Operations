"""Tests for enterprise incident REST API endpoints."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from backend.app.core.config import Settings
from backend.app.core.database import Base, Database
from backend.app.main import create_app
from backend.app.services.incident import IncidentService

INCIDENTS_URL = "/api/v1/incidents"


@pytest.fixture
def client(tmp_path) -> Iterator[TestClient]:
    """Create an isolated incident API test client."""

    database_path = tmp_path / "incidents.db"

    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={
            "check_same_thread": False,
        },
    )

    Base.metadata.create_all(engine)

    database = Database(engine)

    application = create_app(
        Settings(
            environment="test",
            _env_file=None,
            db_password=None,
        ),
        database=database,
    )

    try:
        with TestClient(application) as test_client:
            yield test_client

    finally:
        database.close()


def incident_payload() -> dict:
    """Generate a valid synthetic incident request."""

    return {
        "title": "Database unavailable",
        "description": "Synthetic database outage.",
        "severity": "critical",
        "affected_service": "payment-database",
        "source": "automated-test",
    }


def create_incident(
    client: TestClient,
    **overrides: str,
) -> dict:
    """Create an incident using the API."""

    payload = incident_payload()
    payload.update(overrides)

    response = client.post(
        INCIDENTS_URL,
        json=payload,
    )

    assert response.status_code == 201

    return response.json()


def test_create_incident_endpoint(
    client: TestClient,
) -> None:
    incident = create_incident(client)

    assert incident["id"]
    assert incident["title"] == "Database unavailable"
    assert incident["severity"] == "critical"
    assert incident["status"] == "open"
    assert incident["created_at"]
    assert incident["resolved_at"] is None


def test_get_incident_endpoint(
    client: TestClient,
) -> None:
    incident = create_incident(client)

    response = client.get(f"{INCIDENTS_URL}/{incident['id']}")

    assert response.status_code == 200
    assert response.json() == incident


def test_get_missing_incident(
    client: TestClient,
) -> None:
    response = client.get(f"{INCIDENTS_URL}/{uuid4()}")

    assert response.status_code == 404


def test_get_invalid_incident_id(
    client: TestClient,
) -> None:
    response = client.get(f"{INCIDENTS_URL}/invalid-uuid")

    assert response.status_code == 422


def test_empty_incident_list(
    client: TestClient,
) -> None:
    response = client.get(INCIDENTS_URL)

    assert response.status_code == 200

    assert response.json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }


def test_incident_filters(
    client: TestClient,
) -> None:
    first = create_incident(client)

    create_incident(
        client,
        title="API failure",
        severity="high",
        affected_service="payment-api",
    )

    response = client.get(
        INCIDENTS_URL,
        params={
            "severity": "critical",
            "status": "open",
            "affected_service": "payment-database",
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["total"] == 1
    assert result["items"][0]["id"] == first["id"]


def test_incident_pagination(
    client: TestClient,
) -> None:
    for index in range(5):
        create_incident(
            client,
            title=f"Incident {index}",
        )

    first = client.get(
        INCIDENTS_URL,
        params={
            "limit": 2,
            "offset": 0,
        },
    )

    second = client.get(
        INCIDENTS_URL,
        params={
            "limit": 2,
            "offset": 2,
        },
    )

    assert first.status_code == 200
    assert second.status_code == 200

    first_page = first.json()
    second_page = second.json()

    assert first_page["total"] == 5
    assert second_page["total"] == 5

    assert len(first_page["items"]) == 2
    assert len(second_page["items"]) == 2

    first_ids = {item["id"] for item in first_page["items"]}

    second_ids = {item["id"] for item in second_page["items"]}

    assert first_ids.isdisjoint(second_ids)


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"severity": "invalid"},
        {"status": "invalid"},
    ],
)
def test_invalid_query_parameters(
    client: TestClient,
    params: dict,
) -> None:
    response = client.get(
        INCIDENTS_URL,
        params=params,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {
            "title": "Missing required fields",
        },
        {
            **incident_payload(),
            "severity": "invalid",
        },
        {
            **incident_payload(),
            "status": "resolved",
        },
    ],
)
def test_invalid_incident_creation(
    client: TestClient,
    payload: dict,
) -> None:
    response = client.post(
        INCIDENTS_URL,
        json=payload,
    )

    assert response.status_code == 422


def test_incident_status_lifecycle(
    client: TestClient,
) -> None:
    incident = create_incident(client)

    url = f"{INCIDENTS_URL}/{incident['id']}/status"

    for status in [
        "acknowledged",
        "investigating",
        "mitigated",
        "resolved",
        "closed",
    ]:
        response = client.patch(
            url,
            json={"status": status},
        )

        assert response.status_code == 200
        assert response.json()["status"] == status

        if status in {"resolved", "closed"}:
            assert response.json()["resolved_at"]


def test_invalid_status_transition(
    client: TestClient,
) -> None:
    incident = create_incident(client)

    response = client.patch(
        f"{INCIDENTS_URL}/{incident['id']}/status",
        json={"status": "closed"},
    )

    assert response.status_code == 409

    retrieved = client.get(f"{INCIDENTS_URL}/{incident['id']}")

    assert retrieved.json()["status"] == "open"


def test_update_missing_incident(
    client: TestClient,
) -> None:
    response = client.patch(
        f"{INCIDENTS_URL}/{uuid4()}/status",
        json={"status": "acknowledged"},
    )

    assert response.status_code == 404


def test_invalid_status_value(
    client: TestClient,
) -> None:
    incident = create_incident(client)

    response = client.patch(
        f"{INCIDENTS_URL}/{incident['id']}/status",
        json={"status": "unsupported"},
    )

    assert response.status_code == 422


def test_database_not_configured() -> None:
    application = create_app(
        Settings(
            environment="test",
            _env_file=None,
            db_password=None,
        )
    )

    with TestClient(application) as test_client:
        health = test_client.get("/health")

        response = test_client.get(INCIDENTS_URL)

    assert health.status_code == 200

    assert response.status_code == 503

    assert response.json() == {"detail": "Database service is unavailable."}


def test_database_error_sanitized(
    client: TestClient,
    monkeypatch,
) -> None:
    def unavailable(*_args, **_kwargs):
        raise OperationalError(
            None,
            None,
            RuntimeError("Synthetic private database error."),
        )

    monkeypatch.setattr(
        IncidentService,
        "list_incidents",
        unavailable,
    )

    response = client.get(INCIDENTS_URL)

    assert response.status_code == 503

    assert response.json() == {"detail": "Database service is unavailable."}

    assert "Synthetic private database error" not in response.text
