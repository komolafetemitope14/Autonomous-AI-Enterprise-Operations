"""Database connection and session management."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.core.config import Settings


class Base(DeclarativeBase):
    """Base class for application database models."""


def create_database_url(settings: Settings) -> URL:
    """Construct the PostgreSQL connection URL."""

    if settings.db_password is None or not settings.db_password.get_secret_value():
        raise ValueError("Database password is not configured.")

    return URL.create(
        drivername="postgresql+psycopg",
        username=settings.db_user,
        password=settings.db_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )


def create_database_engine(settings: Settings) -> Engine:
    """Create a configured SQLAlchemy database engine."""

    return create_engine(
        create_database_url(settings),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_timeout=10,
        connect_args={
            "connect_timeout": 5,
        },
        hide_parameters=True,
    )


class Database:
    """Manage database connections and sessions."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

        self.session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> "Database":
        """Initialize database management from settings."""

        engine = create_database_engine(settings)

        return cls(engine)

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Provide a managed database session."""

        with self.session_factory() as session:
            yield session

    def close(self) -> None:
        """Release database connection pool resources."""

        self.engine.dispose()
