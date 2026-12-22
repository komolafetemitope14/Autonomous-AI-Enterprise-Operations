"""Tests for incident event consumption."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pika
import pytest

from backend.app.core.messaging import (
    RabbitMQUnavailableError,
)
from backend.app.core.topology import INVESTIGATION_QUEUE
from backend.app.messaging.consumer import (
    MAX_EVENT_BYTES,
    ConsumerOutcome,
    EventConsumer,
    EventProcessingError,
)
from backend.app.schemas.events import (
    create_incident_created_event,
)


@pytest.fixture
def consumer_components():
    """Create simulated broker and consumer components."""

    event = create_incident_created_event(uuid4())

    properties = pika.BasicProperties(
        content_type="application/json",
        content_encoding="utf-8",
        delivery_mode=2,
        message_id=str(event.event_id),
        type=event.event_type,
        headers={
            "event_version": event.event_version,
        },
    )

    method = SimpleNamespace(delivery_tag=1)

    body = event.model_dump_json().encode("utf-8")

    channel = Mock()

    channel.basic_get.return_value = (
        method,
        properties,
        body,
    )

    broker = Mock()

    broker.channel.return_value = nullcontext(channel)

    handler = Mock()

    consumer = EventConsumer(
        broker,
        handler,
    )

    return consumer, broker, channel, handler, event


def test_empty_queue(
    consumer_components,
) -> None:
    consumer, _broker, channel, handler, _event = consumer_components

    channel.basic_get.return_value = (
        None,
        None,
        None,
    )

    assert consumer.consume_one() == ConsumerOutcome.EMPTY

    handler.assert_not_called()

    channel.basic_ack.assert_not_called()


def test_successful_consumption(
    consumer_components,
) -> None:
    consumer, _broker, channel, handler, event = consumer_components

    def handle(received):
        assert received == event

        channel.basic_ack.assert_not_called()

    handler.side_effect = handle

    assert consumer.consume_one() == ConsumerOutcome.PROCESSED

    channel.basic_get.assert_called_once_with(
        queue=INVESTIGATION_QUEUE,
        auto_ack=False,
    )

    handler.assert_called_once_with(event)

    channel.basic_ack.assert_called_once_with(delivery_tag=1)

    channel.basic_reject.assert_not_called()

    channel.basic_nack.assert_not_called()


def test_handler_failure_requeues_event(
    consumer_components,
) -> None:
    consumer, _broker, channel, handler, _event = consumer_components

    handler.side_effect = RuntimeError("Simulated processing failure")

    with pytest.raises(EventProcessingError):
        consumer.consume_one()

    channel.basic_nack.assert_called_once_with(
        delivery_tag=1,
        multiple=False,
        requeue=True,
    )

    channel.basic_ack.assert_not_called()

    channel.basic_reject.assert_not_called()


@pytest.mark.parametrize(
    "failure",
    [
        "malformed-json",
        "oversized-body",
        "missing-properties",
        "wrong-content-type",
        "wrong-content-encoding",
        "wrong-message-id",
        "wrong-event-type",
        "wrong-event-version",
    ],
)
def test_invalid_delivery_rejected(
    consumer_components,
    failure,
) -> None:
    consumer, _broker, channel, handler, _event = consumer_components

    method, properties, body = channel.basic_get.return_value

    if failure == "malformed-json":
        body = b"invalid-json"

    elif failure == "oversized-body":
        body = b"x" * (MAX_EVENT_BYTES + 1)

    elif failure == "missing-properties":
        properties = None

    elif failure == "wrong-content-type":
        properties.content_type = "text/plain"

    elif failure == "wrong-content-encoding":
        properties.content_encoding = "ascii"

    elif failure == "wrong-message-id":
        properties.message_id = str(uuid4())

    elif failure == "wrong-event-type":
        properties.type = "unknown.event"

    elif failure == "wrong-event-version":
        properties.headers = {
            "event_version": "99.0",
        }

    channel.basic_get.return_value = (
        method,
        properties,
        body,
    )

    assert consumer.consume_one() == ConsumerOutcome.REJECTED

    handler.assert_not_called()

    channel.basic_reject.assert_called_once_with(
        delivery_tag=1,
        requeue=False,
    )

    channel.basic_ack.assert_not_called()

    channel.basic_nack.assert_not_called()


def test_acknowledgment_failure_propagates(
    consumer_components,
) -> None:
    consumer, _broker, channel, handler, event = consumer_components

    channel.basic_ack.side_effect = pika.exceptions.AMQPConnectionError()

    with pytest.raises(
        pika.exceptions.AMQPConnectionError,
    ):
        consumer.consume_one()

    handler.assert_called_once_with(event)


def test_broker_failure_propagates(
    consumer_components,
) -> None:
    consumer, broker, _channel, handler, _event = consumer_components

    broker.channel.side_effect = RabbitMQUnavailableError("Simulated broker failure")

    with pytest.raises(RabbitMQUnavailableError):
        consumer.consume_one()

    handler.assert_not_called()
