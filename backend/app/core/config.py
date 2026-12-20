"""Application configuration."""

from typing import Literal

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
