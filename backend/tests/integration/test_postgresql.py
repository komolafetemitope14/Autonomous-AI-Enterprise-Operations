"""Integration tests using a real PostgreSQL database."""

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from queue import Queue
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.main import create_app
from backend.app.models import IncidentStatus
from backend.app.repositories.incident import IncidentRepository
from backend.app.schemas.incident import IncidentCreate
from backend.app.services.incident import (
    IncidentService,
    InvalidIncidentTransitionError,
)

pytestmark = pytest.mark.skipif(
    os.getenv("AO_RUN_POSTGRES_TESTS") != "1",
    reason="PostgreSQL integration tests are opt-in.",
)

INCIDENTS_URL = "/api/v1/incidents"


@pytest.fixture
def settings() -> Settings:
    """Load isolated integration database configuration."""

    config = Settings(environment="test")

    expected_database = os.getenv(
        "AO_DB_NAME",
        "",
    )

    assert expected_database.startswith("ao_test_")

    assert config.db_name == expected_database

    assert config.db_host in {
        "127.0.0.1",
        "localhost",
    }

    return config


@pytest.fixture
def database(
    settings: Settings,
) -> Iterator[Database]:
    """Connect to the isolated PostgreSQL database."""

    db = Database.from_settings(settings)

    try:
        with db.session() as session:
            actual_database = session.execute(
                text("SELECT current_database()")
            ).scalar_one()

            assert actual_database == settings.db_name

        yield db

    finally:
        db.close()


@pytest.fixture
def client(
    settings: Settings,
    database: Database,
) -> Iterator[TestClient]:
    """Create an API client backed by PostgreSQL."""

    application = create_app(
        settings,
        database=database,
    )

    with TestClient(application) as test_client:
        yield test_client


def incident_payload(
    **overrides: str,
) -> dict:
    """Generate synthetic incident information."""

    payload = {
        "title": "Database unavailable",
        "description": "Synthetic PostgreSQL integration test.",
        "severity": "critical",
        "affected_service": "payment-database",
        "source": (f"postgres-test-{uuid4().hex}"),
    }

    payload.update(overrides)

    return payload


def create_incident(
    client: TestClient,
    **overrides: str,
) -> dict:
    """Create an incident through the HTTP interface."""

    response = client.post(
        INCIDENTS_URL,
        json=incident_payload(**overrides),
    )

    assert response.status_code == 201

    return response.json()


def test_postgresql_migration(
    database: Database,
) -> None:
    """Verify the migrated PostgreSQL schema."""

    with database.session() as session:
        revision = session.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()

        table = session.execute(
            text("SELECT to_regclass('public.incidents')")
        ).scalar_one()

    assert revision == "0001"
    assert table is not None


def test_postgresql_http_lifecycle(
    client: TestClient,
) -> None:
    """Verify the incident lifecycle through HTTP."""

    incident = create_incident(client)

    assert incident["status"] == "open"

    url = f"{INCIDENTS_URL}/{incident['id']}/status"

    invalid = client.patch(
        url,
        json={"status": "closed"},
    )

    assert invalid.status_code == 409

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

    final = client.get(f"{INCIDENTS_URL}/{incident['id']}")

    assert final.status_code == 200
    assert final.json()["status"] == "closed"
    assert final.json()["resolved_at"] is not None


def test_postgresql_persistence_after_restart(
    settings: Settings,
) -> None:
    """Verify persistence across application instances."""

    first_application = create_app(settings)

    with TestClient(first_application) as client:
        original = create_incident(client)

    second_application = create_app(settings)

    with TestClient(second_application) as client:
        response = client.get(f"{INCIDENTS_URL}/{original['id']}")

    assert response.status_code == 200

    assert response.json() == original


def test_postgresql_filter_and_pagination(
    client: TestClient,
) -> None:
    """Verify filtering and pagination against PostgreSQL."""

    service_name = f"test-api-{uuid4().hex}"

    for index in range(5):
        create_incident(
            client,
            title=f"API incident {index}",
            affected_service=service_name,
        )

    create_incident(
        client,
        title="Unrelated incident",
        affected_service="unrelated-service",
    )

    first = client.get(
        INCIDENTS_URL,
        params={
            "affected_service": service_name,
            "severity": "critical",
            "status": "open",
            "limit": 3,
            "offset": 0,
        },
    )

    second = client.get(
        INCIDENTS_URL,
        params={
            "affected_service": service_name,
            "severity": "critical",
            "status": "open",
            "limit": 3,
            "offset": 3,
        },
    )

    assert first.status_code == 200
    assert second.status_code == 200

    first_page = first.json()
    second_page = second.json()

    assert first_page["total"] == 5
    assert second_page["total"] == 5

    assert len(first_page["items"]) == 3
    assert len(second_page["items"]) == 2

    first_ids = {item["id"] for item in first_page["items"]}

    second_ids = {item["id"] for item in second_page["items"]}

    assert first_ids.isdisjoint(second_ids)


def test_postgresql_constraints(
    database: Database,
) -> None:
    """Verify PostgreSQL rejects unsupported severity."""

    with database.session() as session:
        service = IncidentService(session)

        incident = service.create(IncidentCreate(**incident_payload()))

        with pytest.raises(IntegrityError):
            session.execute(
                text(
                    "UPDATE incidents SET severity = :severity WHERE id = :incident_id"
                ),
                {
                    "severity": "urgent",
                    "incident_id": incident.id,
                },
            )

        session.rollback()

        stored = service.get(incident.id)

        assert stored.severity.value == "critical"


def test_postgresql_concurrent_transition(
    database: Database,
) -> None:
    """Verify concurrent status changes are coordinated."""

    with database.session() as session:
        service = IncidentService(session)

        incident = service.create(IncidentCreate(**incident_payload()))

        service.update_status(
            incident.id,
            IncidentStatus.ACKNOWLEDGED,
        )

        service.update_status(
            incident.id,
            IncidentStatus.INVESTIGATING,
        )

    worker_pid: Queue[int] = Queue()

    def competing_update() -> bool:
        with database.session() as session:
            session.execute(text("SET LOCAL statement_timeout = '15s'"))

            pid = session.execute(text("SELECT pg_backend_pid()")).scalar_one()

            worker_pid.put(pid)

            try:
                IncidentService(session).update_status(
                    incident.id,
                    IncidentStatus.MITIGATED,
                )

            except InvalidIncidentTransitionError:
                return True

            return False

    with (
        ThreadPoolExecutor(max_workers=1) as executor,
        database.session() as holder,
    ):
        repository = IncidentRepository(holder)

        locked_incident = repository.get(
            incident.id,
            for_update=True,
        )

        assert locked_incident is not None

        future = executor.submit(competing_update)

        pid = worker_pid.get(timeout=5)

        deadline = monotonic() + 8

        blocked = False

        while monotonic() < deadline:
            blockers = holder.execute(
                text("SELECT pg_blocking_pids(:pid)"),
                {"pid": pid},
            ).scalar_one()

            if blockers:
                blocked = True
                break

            sleep(0.05)

        assert blocked, "Competing transaction did not wait for the incident row lock."

        locked_incident.status = IncidentStatus.RESOLVED

        locked_incident.resolved_at = datetime.now(UTC)

        repository.save(locked_incident)

        holder.commit()

        assert future.result(timeout=10) is True

    with database.session() as session:
        final = IncidentService(session).get(incident.id)

        assert final.status == IncidentStatus.RESOLVED
        assert final.resolved_at is not None
