"""Application configuration."""

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-based application settings."""

    model_config = SettingsConfigDict(
        env_prefix="AO_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "Autonomous AI Enterprise Operations"

    version: str = "0.1.0"

    environment: Literal[
        "development",
        "test",
        "production",
    ] = "development"

    debug: bool = False

    # PostgreSQL configuration

    db_host: str = Field(
        default="127.0.0.1",
        min_length=1,
    )

    db_port: int = Field(
        default=55432,
        ge=1,
        le=65535,
    )

    db_name: str = Field(
        default="enterprise_operations",
        min_length=1,
    )

    db_user: str = Field(
        default="ao_app",
        min_length=1,
    )

    db_password: SecretStr | None = None
