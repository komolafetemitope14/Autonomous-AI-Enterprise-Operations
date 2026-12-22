"""Tests for incident event publishing."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pika
import pytest

from backend.app.core.messaging import (
    RabbitMQUnavailableError,
)
from backend.app.core.topology import (
    INCIDENT_CREATED_ROUTING_KEY,
    INCIDENT_EXCHANGE,
)
from backend.app.messaging.publisher import (
    EventConfirmationError,
    EventPublisher,
    EventRejectedError,
    EventUnroutableError,
)
from backend.app.schemas.events import (
    IncidentCreatedEvent,
    create_incident_created_event,
)


@pytest.fixture
def publisher_components():
    """Provide simulated broker and channel objects."""

    channel = Mock()
    broker = Mock()

    broker.channel.return_value = nullcontext(channel)

    publisher = EventPublisher(
        broker,
        confirm_timeout=0.05,
    )

    event = create_incident_created_event(uuid4())

    return publisher, broker, channel, event


def send_confirmation(channel, method) -> None:
    """Simulate a RabbitMQ confirmation callback."""

    callback = channel.confirm_delivery.call_args.args[0]

    callback(SimpleNamespace(method=method))


def test_publish_success(
    publisher_components,
) -> None:
    publisher, broker, channel, event = publisher_components

    def acknowledge(**_kwargs):
        send_confirmation(
            channel,
            pika.spec.Basic.Ack(delivery_tag=1),
        )

    channel.basic_publish.side_effect = acknowledge

    publisher.publish(event)

    broker.channel.assert_called_once()

    channel.confirm_delivery.assert_called_once()

    channel.add_on_return_callback.assert_called_once()

    channel.basic_publish.assert_called_once()

    arguments = channel.basic_publish.call_args.kwargs

    assert arguments["exchange"] == INCIDENT_EXCHANGE

    assert arguments["routing_key"] == INCIDENT_CREATED_ROUTING_KEY

    assert arguments["mandatory"] is True

    properties = arguments["properties"]

    assert properties.delivery_mode == 2

    assert properties.content_type == "application/json"

    assert properties.content_encoding == "utf-8"

    assert properties.message_id == str(event.event_id)

    assert properties.type == "incident.created"

    assert properties.headers == {
        "event_version": "1.0",
    }

    restored = IncidentCreatedEvent.model_validate_json(arguments["body"])

    assert restored == event


def test_unroutable_event(
    publisher_components,
) -> None:
    publisher, _broker, channel, event = publisher_components

    def return_message(**kwargs):
        callback = channel.add_on_return_callback.call_args.args[0]

        callback(
            channel,
            None,
            kwargs["properties"],
            kwargs["body"],
        )

        send_confirmation(
            channel,
            pika.spec.Basic.Ack(delivery_tag=1),
        )

    channel.basic_publish.side_effect = return_message

    with pytest.raises(EventUnroutableError):
        publisher.publish(event)


def test_rejected_event(
    publisher_components,
) -> None:
    publisher, _broker, channel, event = publisher_components

    def reject(**_kwargs):
        send_confirmation(
            channel,
            pika.spec.Basic.Nack(delivery_tag=1),
        )

    channel.basic_publish.side_effect = reject

    with pytest.raises(EventRejectedError):
        publisher.publish(event)


def test_confirmation_timeout(
    publisher_components,
) -> None:
    publisher, _broker, _channel, event = publisher_components

    with pytest.raises(
        EventConfirmationError,
        match="confirmation timed out",
    ):
        publisher.publish(event)


def test_broker_unavailable(
    publisher_components,
) -> None:
    publisher, broker, _channel, event = publisher_components

    broker.channel.side_effect = RabbitMQUnavailableError("Simulated broker failure")

    with pytest.raises(EventConfirmationError):
        publisher.publish(event)


def test_publish_failure(
    publisher_components,
) -> None:
    publisher, _broker, channel, event = publisher_components

    channel.basic_publish.side_effect = pika.exceptions.AMQPConnectionError()

    with pytest.raises(EventConfirmationError):
        publisher.publish(event)


def test_confirmation_setup_failure(
    publisher_components,
) -> None:
    publisher, _broker, channel, event = publisher_components

    channel.confirm_delivery.side_effect = TimeoutError(
        "Simulated confirmation setup failure"
    )

    with pytest.raises(EventConfirmationError):
        publisher.publish(event)

    channel.basic_publish.assert_not_called()


@pytest.mark.parametrize(
    "timeout",
    [
        0,
        -1,
        float("inf"),
        float("nan"),
    ],
)
def test_invalid_confirmation_timeout(
    timeout,
) -> None:
    with pytest.raises(ValueError):
        EventPublisher(
            Mock(),
            confirm_timeout=timeout,
        )
