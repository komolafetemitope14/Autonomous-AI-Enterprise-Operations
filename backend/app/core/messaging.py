"""RabbitMQ configuration and connection management."""

from collections.abc import Iterator
from contextlib import contextmanager

import pika
from pika.adapters.thread_safe_connection import Channel
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class RabbitMQSettings(BaseSettings):
    """Environment-based RabbitMQ configuration."""

    model_config = SettingsConfigDict(
        env_prefix="AO_RABBITMQ_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = Field(
        default="127.0.0.1",
        min_length=1,
    )

    port: int = Field(
        default=5672,
        ge=1,
        le=65535,
    )

    user: str = Field(
        default="ao_rabbit_admin",
        min_length=1,
    )

    password: SecretStr | None = None

    vhost: str = Field(
        default="enterprise_operations",
        min_length=1,
    )

    heartbeat: int = Field(
        default=30,
        ge=1,
        le=600,
    )


class RabbitMQUnavailableError(RuntimeError):
    """Raised when RabbitMQ cannot be reached."""


def create_connection_parameters(
    settings: RabbitMQSettings,
) -> pika.ConnectionParameters:
    """Build RabbitMQ connection parameters."""

    if settings.password is None or not settings.password.get_secret_value():
        raise ValueError("RabbitMQ password is not configured.")

    credentials = pika.PlainCredentials(
        username=settings.user,
        password=settings.password.get_secret_value(),
    )

    return pika.ConnectionParameters(
        host=settings.host,
        port=settings.port,
        virtual_host=settings.vhost,
        credentials=credentials,
        heartbeat=settings.heartbeat,
        connection_attempts=1,
        socket_timeout=5,
        stack_timeout=10,
        blocked_connection_timeout=5,
    )


class RabbitMQ:
    """Manage RabbitMQ connections and channels."""

    def __init__(
        self,
        settings: RabbitMQSettings,
    ) -> None:
        self.settings = settings

    @contextmanager
    def connection(self) -> Iterator[pika.Connection]:
        """Open and safely close a RabbitMQ connection."""

        parameters = create_connection_parameters(self.settings)

        try:
            connection = pika.Connection(parameters)

        except (pika.exceptions.AMQPError, OSError):
            raise RabbitMQUnavailableError(
                "RabbitMQ connection could not be established."
            ) from None

        try:
            yield connection

        finally:
            connection.close()

    @contextmanager
    def channel(self) -> Iterator[Channel]:
        """Provide a channel for messaging operations."""

        with self.connection() as connection:
            try:
                channel = connection.channel()

            except (pika.exceptions.AMQPError, OSError):
                raise RabbitMQUnavailableError(
                    "RabbitMQ channel could not be opened."
                ) from None

            yield channel
