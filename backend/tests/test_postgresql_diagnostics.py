"""Tests for read only PostgreSQL diagnostics."""

from unittest.mock import MagicMock, call

import psycopg
import pytest
from pydantic import SecretStr

from backend.app.core.config import Settings
from backend.app.diagnostics.postgresql import (
    check_postgresql,
)
from backend.app.diagnostics.registry import DiagnosticRegistry
from backend.app.schemas.diagnostics import (
    DiagnosticStatus,
    DiagnosticTarget,
    DiagnosticToolName,
)


@pytest.fixture
def settings() -> Settings:
    """Create synthetic database settings."""

    return Settings(
        _env_file=None,
        environment="test",
        db_host="127.0.0.1",
        db_port=55432,
        db_name="ao_diagnostic_test",
        db_user="ao_test",
        db_password=SecretStr("synthetic-test-password"),
    )


@pytest.fixture
def connection_mock(monkeypatch):
    """Replace the PostgreSQL driver with a controlled mock."""

    connect = MagicMock()

    connection = connect.return_value.__enter__.return_value

    cursor = connection.cursor.return_value.__enter__.return_value

    cursor.fetchone.side_effect = [
        ("on",),
        (1,),
    ]

    monkeypatch.setattr(
        psycopg,
        "connect",
        connect,
    )

    return connect, cursor


def test_successful_postgresql_diagnostic(
    settings,
    connection_mock,
) -> None:
    evidence = check_postgresql(settings)

    assert evidence.status == DiagnosticStatus.HEALTHY

    assert evidence.target == DiagnosticTarget.POSTGRESQL

    assert evidence.tool == (DiagnosticToolName.POSTGRESQL_CONNECTIVITY)

    assert evidence.metrics == {
        "connection_successful": True,
        "transaction_read_only": True,
        "query_successful": True,
    }

    assert evidence.duration_ms >= 0


def test_read_only_connection_configuration(
    settings,
    connection_mock,
) -> None:
    connect, _ = connection_mock

    check_postgresql(settings)

    connect.assert_called_once()

    arguments = connect.call_args.kwargs

    assert arguments["host"] == "127.0.0.1"
    assert arguments["port"] == 55432
    assert arguments["dbname"] == "ao_diagnostic_test"
    assert arguments["user"] == "ao_test"
    assert arguments["connect_timeout"] == 3

    assert arguments["autocommit"] is True

    assert "default_transaction_read_only=on" in arguments["options"]

    assert "statement_timeout=3000" in arguments["options"]

    assert "lock_timeout=1000" in arguments["options"]


def test_only_approved_queries_executed(
    settings,
    connection_mock,
) -> None:
    _, cursor = connection_mock

    check_postgresql(settings)

    assert cursor.execute.call_args_list == [
        call("SHOW transaction_read_only"),
        call("SELECT 1"),
    ]


def test_connection_and_cursor_closed(
    settings,
    connection_mock,
) -> None:
    connect, _ = connection_mock

    check_postgresql(settings)

    connection_context = connect.return_value

    connection = connection_context.__enter__.return_value

    connection.cursor.return_value.__exit__.assert_called_once()

    connection_context.__exit__.assert_called_once()


@pytest.mark.parametrize(
    "password",
    [None, SecretStr("")],
)
def test_missing_database_credentials(
    settings,
    connection_mock,
    password,
) -> None:
    connect, _ = connection_mock

    settings = settings.model_copy(update={"db_password": password})

    evidence = check_postgresql(settings)

    assert evidence.status == DiagnosticStatus.UNKNOWN

    connect.assert_not_called()


def test_postgresql_connection_failure(
    settings,
    connection_mock,
) -> None:
    connect, _ = connection_mock

    connect.side_effect = psycopg.OperationalError(
        "Synthetic password=private-test-secret"
    )

    evidence = check_postgresql(settings)

    assert evidence.status == DiagnosticStatus.UNAVAILABLE

    assert evidence.metrics["connection_successful"] is False

    assert "private-test-secret" not in (evidence.model_dump_json())


def test_postgresql_query_failure(
    settings,
    connection_mock,
) -> None:
    _, cursor = connection_mock

    cursor.execute.side_effect = [
        None,
        psycopg.OperationalError("Synthetic query failure"),
    ]

    evidence = check_postgresql(settings)

    assert evidence.status == DiagnosticStatus.DEGRADED

    assert evidence.metrics["connection_successful"] is True

    assert evidence.metrics["transaction_read_only"] is True


def test_unexpected_database_error(
    settings,
    connection_mock,
) -> None:
    _, cursor = connection_mock

    cursor.execute.side_effect = psycopg.ProgrammingError(
        "Synthetic internal database details"
    )

    evidence = check_postgresql(settings)

    assert evidence.status == DiagnosticStatus.UNKNOWN

    assert "internal database details" not in (evidence.model_dump_json())


@pytest.mark.parametrize(
    "read_only_result",
    [
        ("off",),
        None,
    ],
)
def test_unverified_read_only_session(
    settings,
    connection_mock,
    read_only_result,
) -> None:
    _, cursor = connection_mock

    cursor.fetchone.side_effect = [
        read_only_result,
    ]

    evidence = check_postgresql(settings)

    assert evidence.status == DiagnosticStatus.UNKNOWN

    cursor.execute.assert_called_once_with("SHOW transaction_read_only")


def test_unexpected_query_result(
    settings,
    connection_mock,
) -> None:
    _, cursor = connection_mock

    cursor.fetchone.side_effect = [
        ("on",),
        (0,),
    ]

    evidence = check_postgresql(settings)

    assert evidence.status == DiagnosticStatus.DEGRADED

    assert evidence.metrics["query_successful"] is False


def test_postgresql_registry_integration(
    settings,
    connection_mock,
) -> None:
    registry = DiagnosticRegistry()

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        lambda: check_postgresql(settings),
    )

    evidence = registry.execute("postgresql.connectivity")

    assert evidence.status == DiagnosticStatus.HEALTHY

    assert evidence.metrics["query_successful"] is True
