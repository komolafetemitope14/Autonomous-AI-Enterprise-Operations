"""Tests for the application health endpoint."""

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.main import create_app


def test_health_endpoint() -> None:
    application = create_app(Settings(environment="test", _env_file=None))

    with TestClient(application) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_development_api_documentation() -> None:
    application = create_app(Settings(environment="development", _env_file=None))

    with TestClient(application) as client:
        assert client.get("/docs").status_code == 200
        assert client.get("/openapi.json").status_code == 200


def test_production_api_documentation_disabled() -> None:
    application = create_app(Settings(environment="production", _env_file=None))

    with TestClient(application) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/health").status_code == 200
