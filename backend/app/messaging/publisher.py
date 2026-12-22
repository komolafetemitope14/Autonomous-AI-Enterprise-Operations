"""Reliable publishing of enterprise incident events."""

from math import isfinite
from queue import Empty, Queue

import pika

from backend.app.core.messaging import (
    RabbitMQ,
    RabbitMQUnavailableError,
)
from backend.app.core.topology import (
    INCIDENT_CREATED_ROUTING_KEY,
    INCIDENT_EXCHANGE,
)
from backend.app.schemas.events import (
    IncidentCreatedEvent,
)


class EventPublishError(RuntimeError):
    """Base error for unsuccessful event publishing."""


class EventUnroutableError(EventPublishError):
    """Raised when an event cannot reach a queue."""


class EventRejectedError(EventPublishError):
    """Raised when the broker negatively acknowledges an event."""


class EventConfirmationError(EventPublishError):
    """Raised when successful publishing cannot be confirmed."""


class EventPublisher:
    """Publish validated incident events to RabbitMQ."""

    def __init__(
        self,
        broker: RabbitMQ,
        confirm_timeout: float = 10.0,
    ) -> None:
        if not isfinite(confirm_timeout) or confirm_timeout <= 0:
            raise ValueError("Confirmation timeout must be positive and finite.")

        self.broker = broker
        self.confirm_timeout = confirm_timeout

    def publish(
        self,
        event: IncidentCreatedEvent,
    ) -> None:
        """Publish one event and verify its broker response."""

        outcomes: Queue[str] = Queue()

        def on_return(
            _channel,
            _method,
            _properties,
            _body,
        ) -> None:
            outcomes.put_nowait("unroutable")

        def on_confirm(method_frame) -> None:
            method = method_frame.method

            if isinstance(method, pika.spec.Basic.Ack):
                outcomes.put_nowait("ack")

            elif isinstance(method, pika.spec.Basic.Nack):
                outcomes.put_nowait("nack")

            else:
                outcomes.put_nowait("unknown")

        body = event.model_dump_json().encode("utf-8")

        properties = pika.BasicProperties(
            content_type="application/json",
            content_encoding="utf-8",
            delivery_mode=2,
            message_id=str(event.event_id),
            type=event.event_type,
            timestamp=int(event.occurred_at.timestamp()),
            headers={
                "event_version": event.event_version,
            },
        )

        try:
            with self.broker.channel() as channel:
                channel.add_on_return_callback(on_return)

                channel.confirm_delivery(on_confirm)

                channel.basic_publish(
                    exchange=INCIDENT_EXCHANGE,
                    routing_key=INCIDENT_CREATED_ROUTING_KEY,
                    body=body,
                    properties=properties,
                    mandatory=True,
                )

                outcome = outcomes.get(timeout=self.confirm_timeout)

                if outcome == "unroutable":
                    raise EventUnroutableError("Incident event could not be routed.")

                if outcome == "nack":
                    raise EventRejectedError("RabbitMQ rejected the incident event.")

                if outcome != "ack":
                    raise EventConfirmationError("Unexpected publisher confirmation.")

        except Empty:
            raise EventConfirmationError(
                "RabbitMQ publisher confirmation timed out."
            ) from None

        except (
            RabbitMQUnavailableError,
            pika.exceptions.AMQPError,
            OSError,
        ):
            raise EventConfirmationError(
                "Incident event publishing could not be confirmed."
            ) from None
