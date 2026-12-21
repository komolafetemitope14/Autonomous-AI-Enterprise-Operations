"""Tests for database configuration and session management."""

import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from backend.app.core.config import Settings
from backend.app.core.database import Database, create_database_url


def test_database_url() -> None:
    settings = Settings(
        _env_file=None,
        db_host="127.0.0.1",
        db_port=55432,
        db_name="enterprise_operations",
        db_user="ao_app",
        db_password=SecretStr("test-password"),
    )

    url = create_database_url(settings)

    assert url.drivername == "postgresql+psycopg"
    assert url.host == "127.0.0.1"
    assert url.port == 55432
    assert url.database == "enterprise_operations"
    assert url.username == "ao_app"


def test_database_url_hides_password() -> None:
    settings = Settings(
        _env_file=None,
        db_password=SecretStr("test-password"),
    )

    url = create_database_url(settings)

    assert "test-password" not in str(url)


@pytest.mark.parametrize(
    "password",
    [None, SecretStr("")],
)
def test_database_password_required(password) -> None:
    settings = Settings(
        _env_file=None,
        db_password=password,
    )

    with pytest.raises(
        ValueError,
        match="Database password is not configured",
    ):
        create_database_url(settings)


def test_database_session() -> None:
    engine = create_engine("sqlite:///:memory:")

    database = Database(engine)

    try:
        with database.session() as session:
            result = session.execute(text("SELECT 1")).scalar_one()

            assert result == 1

    finally:
        database.close()


def test_database_session_commit() -> None:
    engine = create_engine("sqlite:///:memory:")

    database = Database(engine)

    try:
        with engine.begin() as connection:
            connection.execute(
                text("CREATE TABLE test_records (id INTEGER PRIMARY KEY)")
            )

        with database.session() as session:
            session.execute(text("INSERT INTO test_records VALUES (1)"))

            session.commit()

        with database.session() as session:
            result = session.execute(
                text("SELECT COUNT(*) FROM test_records")
            ).scalar_one()

            assert result == 1

    finally:
        database.close()


def test_database_session_rollback() -> None:
    engine = create_engine("sqlite:///:memory:")

    database = Database(engine)

    try:
        with engine.begin() as connection:
            connection.execute(
                text("CREATE TABLE test_records (id INTEGER PRIMARY KEY)")
            )

        with pytest.raises(RuntimeError), database.session() as session:
            session.execute(text("INSERT INTO test_records VALUES (1)"))

            raise RuntimeError("Simulated database failure")

        with database.session() as session:
            result = session.execute(
                text("SELECT COUNT(*) FROM test_records")
            ).scalar_one()

            assert result == 0

    finally:
        database.close()
