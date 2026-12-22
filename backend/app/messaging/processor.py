"""Transactional and idempotent incident event processing."""

from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy.orm import Session

from backend.app.core.database import Database
from backend.app.repositories.processed_event import (
    ProcessedEventRepository,
)
from backend.app.schemas.events import IncidentCreatedEvent


class ProcessingOutcome(StrEnum):
    """Possible transactional processing outcomes."""

    PROCESSED = "processed"
    DUPLICATE = "duplicate"


class TransactionalEventProcessor:
    """Prevent duplicate transactional event processing."""

    def __init__(
        self,
        database: Database,
        handler: Callable[
            [Session, IncidentCreatedEvent],
            None,
        ],
    ) -> None:
        self.database = database

        self.handler = handler

    def process(
        self,
        event: IncidentCreatedEvent,
    ) -> ProcessingOutcome:
        """Process the event and receipt in one transaction."""

        with (
            self.database.session() as session,
            session.begin(),
        ):
            repository = ProcessedEventRepository(session)

            receipt = repository.claim(event)

            if receipt is None:
                return ProcessingOutcome.DUPLICATE

            # The handler must use this transaction.
            # It must not commit or roll back independently.
            self.handler(
                session,
                event,
            )

            receipt.processed_at = datetime.now(UTC)

            return ProcessingOutcome.PROCESSED

    def __call__(
        self,
        event: IncidentCreatedEvent,
    ) -> None:
        """Provide a handler compatible with EventConsumer."""

        self.process(event)
