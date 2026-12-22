"""Tests for RabbitMQ configuration and connectivity."""

from unittest.mock import Mock

import pika
import pytest
from pydantic import SecretStr, ValidationError

from backend.app.core.messaging import (
    RabbitMQ,
    RabbitMQSettings,
    RabbitMQUnavailableError,
    create_connection_parameters,
)


@pytest.fixture
def settings() -> RabbitMQSettings:
    return RabbitMQSettings(
        _env_file=None,
        host="127.0.0.1",
        port=5672,
        user="test_user",
        password=SecretStr("test-password"),
        vhost="test_operations",
        heartbeat=30,
    )


def test_connection_parameters(settings) -> None:
    parameters = create_connection_parameters(settings)

    assert parameters.host == "127.0.0.1"
    assert parameters.port == 5672
    assert parameters.virtual_host == "test_operations"
    assert parameters.heartbeat == 30
    assert parameters.credentials.username == "test_user"


def test_password_hidden(settings) -> None:
    assert "test-password" not in repr(settings)


@pytest.mark.parametrize(
    "password",
    [None, SecretStr("")],
)
def test_password_required(settings, password) -> None:
    settings.password = password

    with pytest.raises(
        ValueError,
        match="RabbitMQ password is not configured",
    ):
        create_connection_parameters(settings)


@pytest.mark.parametrize(
    "port",
    [0, 65536],
)
def test_invalid_port_rejected(port) -> None:
    with pytest.raises(ValidationError):
        RabbitMQSettings(
            _env_file=None,
            port=port,
        )


def test_connection_lifecycle(
    settings,
    monkeypatch,
) -> None:
    connection = Mock()

    factory = Mock(return_value=connection)

    monkeypatch.setattr(
        pika,
        "Connection",
        factory,
    )

    broker = RabbitMQ(settings)

    with broker.connection() as active_connection:
        assert active_connection is connection

    factory.assert_called_once()
    connection.close.assert_called_once()


def test_connection_cleanup_after_error(
    settings,
    monkeypatch,
) -> None:
    connection = Mock()

    monkeypatch.setattr(
        pika,
        "Connection",
        Mock(return_value=connection),
    )

    broker = RabbitMQ(settings)

    with (
        pytest.raises(
            RuntimeError,
            match="Simulated application failure",
        ),
        broker.connection(),
    ):
        raise RuntimeError("Simulated application failure")

    connection.close.assert_called_once()


def test_connection_failure(
    settings,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        pika,
        "Connection",
        Mock(side_effect=pika.exceptions.AMQPConnectionError()),
    )

    broker = RabbitMQ(settings)

    with (
        pytest.raises(
            RabbitMQUnavailableError,
            match="RabbitMQ connection could not be established",
        ),
        broker.connection(),
    ):
        pytest.fail("Connection should not succeed.")


def test_channel_lifecycle(
    settings,
    monkeypatch,
) -> None:
    connection = Mock()
    channel = Mock()

    connection.channel.return_value = channel

    monkeypatch.setattr(
        pika,
        "Connection",
        Mock(return_value=connection),
    )

    broker = RabbitMQ(settings)

    with broker.channel() as active_channel:
        assert active_channel is channel

    connection.channel.assert_called_once()
    connection.close.assert_called_once()


def test_channel_failure(
    settings,
    monkeypatch,
) -> None:
    connection = Mock()

    connection.channel.side_effect = TimeoutError("Channel timeout")

    monkeypatch.setattr(
        pika,
        "Connection",
        Mock(return_value=connection),
    )

    broker = RabbitMQ(settings)

    with (
        pytest.raises(
            RabbitMQUnavailableError,
            match="RabbitMQ channel could not be opened",
        ),
        broker.channel(),
    ):
        pytest.fail("Channel should not succeed.")

    connection.close.assert_called_once()


def test_environment_configuration(
    monkeypatch,
) -> None:
    monkeypatch.setenv(
        "AO_RABBITMQ_HOST",
        "rabbitmq-test",
    )

    monkeypatch.setenv(
        "AO_RABBITMQ_PORT",
        "5673",
    )

    settings = RabbitMQSettings(
        _env_file=None,
    )

    assert settings.host == "rabbitmq-test"
    assert settings.port == 5673
