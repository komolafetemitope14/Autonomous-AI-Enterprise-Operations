"""Persistent models for reliable incident event processing."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database import Base


class OutboxEvent(Base):
    """Persistent incident event awaiting publication."""

    __tablename__ = "outbox_events"

    __table_args__ = (
        UniqueConstraint(
            "incident_id",
            "event_type",
            name="uq_outbox_incident_event_type",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_outbox_attempt_count",
        ),
        CheckConstraint(
            "published_at IS NULL OR failed_at IS NULL",
            name="ck_outbox_terminal_state",
        ),
        Index(
            "ix_outbox_events_dispatch",
            "published_at",
            "failed_at",
            "available_at",
            "created_at",
        ),
    )

    event_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
    )

    incident_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "incidents.id",
            ondelete="RESTRICT",
        ),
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

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )

    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    failed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_error: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )


class ProcessedEvent(Base):
    """Record of an event processed successfully."""

    __tablename__ = "processed_events"

    __table_args__ = (
        Index(
            "ix_processed_events_incident_id",
            "incident_id",
        ),
    )

    event_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
    )

    incident_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "incidents.id",
            ondelete="RESTRICT",
        ),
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

    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
