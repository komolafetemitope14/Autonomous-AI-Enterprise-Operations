"""Alembic migration environment."""

from alembic import context

from backend.app.core.config import Settings
from backend.app.core.database import create_database_engine
from backend.app.models import Incident

target_metadata = Incident.metadata


def run_migrations_offline() -> None:
    """Generate PostgreSQL migration SQL without connecting."""

    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={
            "paramstyle": "named",
        },
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Apply migrations to the configured PostgreSQL database."""

    settings = Settings()

    engine = create_database_engine(settings)

    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                compare_server_default=True,
            )

            with context.begin_transaction():
                context.run_migrations()

    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
