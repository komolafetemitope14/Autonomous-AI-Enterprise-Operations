"""Validated consumption of enterprise incident events."""

from collections.abc import Callable
from enum import StrEnum

import pika
from pika.adapters.thread_safe_connection import Channel
from pydantic import ValidationError

from backend.app.core.messaging import RabbitMQ
from backend.app.core.topology import INVESTIGATION_QUEUE
from backend.app.messaging.retry_policy import (
    PersistentRetryPolicy,
    RetryDecision,
)
from backend.app.repositories.processed_event import (
    EventReceiptConflictError,
)
from backend.app.schemas.events import (
    IncidentCreatedEvent,
)

MAX_EVENT_BYTES = 16384


class ConsumerOutcome(StrEnum):
    """Possible outcomes of event consumption."""

    EMPTY = "empty"
    PROCESSED = "processed"
    REJECTED = "rejected"
    DUPLICATE = "duplicate"
    DEFERRED = "deferred"
    RETRY_SCHEDULED = "retry_scheduled"


class InvalidEventError(ValueError):
    """Raised when an incoming event is invalid."""


class EventProcessingError(RuntimeError):
    """Raised when an event handler cannot complete."""


def validate_delivery(
    properties: pika.BasicProperties | None,
    body: bytes | None,
) -> IncidentCreatedEvent:
    """Validate an incoming message and its metadata."""

    if properties is None:
        raise InvalidEventError("Message properties are missing.")

    if not isinstance(body, bytes):
        raise InvalidEventError("Message body is missing or invalid.")

    if not body or len(body) > MAX_EVENT_BYTES:
        raise InvalidEventError("Message size is invalid.")

    if properties.content_type != "application/json":
        raise InvalidEventError("Unsupported message content type.")

    if properties.content_encoding != "utf-8":
        raise InvalidEventError("Unsupported message encoding.")

    try:
        event = IncidentCreatedEvent.model_validate_json(body)

    except ValidationError:
        raise InvalidEventError("Incident event validation failed.") from None

    if properties.message_id != str(event.event_id):
        raise InvalidEventError("Message and event identifiers do not match.")

    if properties.type != event.event_type:
        raise InvalidEventError("Message and event types do not match.")

    headers = properties.headers or {}

    if headers.get("event_version") != event.event_version:
        raise InvalidEventError("Message and event versions do not match.")

    return event


class EventConsumer:
    """Receive and process validated incident events."""

    def __init__(
        self,
        broker: RabbitMQ,
        handler: Callable[[IncidentCreatedEvent], None],
        retry_policy: PersistentRetryPolicy | None = None,
    ) -> None:
        self.broker = broker

        self.handler = handler

        self.retry_policy = retry_policy

    @staticmethod
    def apply_decision(
        channel: Channel,
        delivery_tag: int,
        decision: RetryDecision,
        *,
        failed_attempt: bool = False,
    ) -> ConsumerOutcome:
        """Apply a persistent retry decision."""

        if decision == RetryDecision.COMPLETED:
            channel.basic_ack(delivery_tag=delivery_tag)

            return ConsumerOutcome.DUPLICATE

        if decision == RetryDecision.REJECT:
            channel.basic_reject(
                delivery_tag=delivery_tag,
                requeue=False,
            )

            return ConsumerOutcome.REJECTED

        if decision == RetryDecision.DEFER:
            channel.basic_nack(
                delivery_tag=delivery_tag,
                multiple=False,
                requeue=True,
            )

            if failed_attempt:
                return ConsumerOutcome.RETRY_SCHEDULED

            return ConsumerOutcome.DEFERRED

        raise RuntimeError("Unexpected consumer retry decision.")

    def consume_one(self) -> ConsumerOutcome:
        """Retrieve and process one incident event."""

        with self.broker.channel() as channel:
            method, properties, body = channel.basic_get(
                queue=INVESTIGATION_QUEUE,
                auto_ack=False,
            )

            if method is None:
                return ConsumerOutcome.EMPTY

            try:
                event = validate_delivery(
                    properties,
                    body,
                )

            except InvalidEventError:
                channel.basic_reject(
                    delivery_tag=method.delivery_tag,
                    requeue=False,
                )

                return ConsumerOutcome.REJECTED

            if self.retry_policy is not None:
                decision = self.retry_policy.before_processing(event)

                if decision != RetryDecision.PROCESS:
                    return self.apply_decision(
                        channel,
                        method.delivery_tag,
                        decision,
                    )

            try:
                self.handler(event)

            except EventReceiptConflictError:
                channel.basic_reject(
                    delivery_tag=method.delivery_tag,
                    requeue=False,
                )

                return ConsumerOutcome.REJECTED

            # Handler boundary: preserve unsuccessful
            # messages and propagate controlled failures.
            except Exception as exc:  # noqa: BLE001
                if self.retry_policy is not None:
                    decision = self.retry_policy.record_failure(
                        event,
                        exc,
                    )

                    return self.apply_decision(
                        channel,
                        method.delivery_tag,
                        decision,
                        failed_attempt=True,
                    )

                channel.basic_nack(
                    delivery_tag=method.delivery_tag,
                    multiple=False,
                    requeue=True,
                )

                raise EventProcessingError(
                    "Incident event processing failed."
                ) from None

            channel.basic_ack(delivery_tag=method.delivery_tag)

            return ConsumerOutcome.PROCESSED
