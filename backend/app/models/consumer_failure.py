"""Persistent failure tracking for incident event consumers."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database import Base


class ConsumerFailure(Base):
    """Persistent consumer failure and retry information."""

    __tablename__ = "consumer_failures"

    __table_args__ = (
        CheckConstraint(
            "failure_count >= 1",
            name="ck_consumer_failure_count",
        ),
        CheckConstraint(
            "("
            "exhausted_at IS NULL "
            "AND next_attempt_at IS NOT NULL"
            ") OR ("
            "exhausted_at IS NOT NULL "
            "AND next_attempt_at IS NULL"
            ")",
            name="ck_consumer_failure_retry_state",
        ),
        Index(
            "ix_consumer_failures_incident_id",
            "incident_id",
        ),
    )

    event_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
    )

    incident_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )

    event_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    event_version: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
    )

    failure_count: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )

    first_failed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    last_failed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    exhausted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_error_code: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
