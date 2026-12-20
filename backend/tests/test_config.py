"""Tests for application configuration."""

from backend.app.core.config import Settings


def test_application_settings(monkeypatch) -> None:
    monkeypatch.setenv("AO_ENVIRONMENT", "test")
    monkeypatch.setenv("AO_SERVICE_NAME", "Enterprise Operations Test")

    settings = Settings(_env_file=None)

    assert settings.environment == "test"
    assert settings.service_name == "Enterprise Operations Test"


def test_debug_disabled_by_default(monkeypatch) -> None:
    monkeypatch.delenv("AO_DEBUG", raising=False)

    settings = Settings(_env_file=None)

    assert settings.debug is False
