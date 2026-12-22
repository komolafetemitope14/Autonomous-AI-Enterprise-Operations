"""Tests for RabbitMQ messaging topology."""

from contextlib import nullcontext
from unittest.mock import Mock, call

import pika
import pytest

from backend.app.core.topology import (
    DEAD_LETTER_EXCHANGE,
    DEAD_LETTER_QUEUE,
    DEAD_LETTER_ROUTING_KEY,
    INCIDENT_CREATED_ROUTING_KEY,
    INCIDENT_EXCHANGE,
    INVESTIGATION_QUEUE,
    declare_topology,
    initialize_topology,
)


def test_exchange_declarations() -> None:
    channel = Mock()

    declare_topology(channel)

    assert channel.exchange_declare.call_args_list == [
        call(
            exchange=INCIDENT_EXCHANGE,
            exchange_type="direct",
            durable=True,
            auto_delete=False,
        ),
        call(
            exchange=DEAD_LETTER_EXCHANGE,
            exchange_type="direct",
            durable=True,
            auto_delete=False,
        ),
    ]


def test_queue_declarations() -> None:
    channel = Mock()

    declare_topology(channel)

    assert channel.queue_declare.call_args_list == [
        call(
            queue=DEAD_LETTER_QUEUE,
            durable=True,
            exclusive=False,
            auto_delete=False,
            arguments={
                "x-queue-type": "classic",
            },
        ),
        call(
            queue=INVESTIGATION_QUEUE,
            durable=True,
            exclusive=False,
            auto_delete=False,
            arguments={
                "x-queue-type": "classic",
                "x-dead-letter-exchange": DEAD_LETTER_EXCHANGE,
                "x-dead-letter-routing-key": DEAD_LETTER_ROUTING_KEY,
            },
        ),
    ]


def test_queue_bindings() -> None:
    channel = Mock()

    declare_topology(channel)

    assert channel.queue_bind.call_args_list == [
        call(
            queue=DEAD_LETTER_QUEUE,
            exchange=DEAD_LETTER_EXCHANGE,
            routing_key=DEAD_LETTER_ROUTING_KEY,
        ),
        call(
            queue=INVESTIGATION_QUEUE,
            exchange=INCIDENT_EXCHANGE,
            routing_key=INCIDENT_CREATED_ROUTING_KEY,
        ),
    ]


def test_topology_initialization() -> None:
    channel = Mock()
    broker = Mock()

    broker.channel.return_value = nullcontext(channel)

    initialize_topology(broker)

    broker.channel.assert_called_once()

    assert channel.exchange_declare.call_count == 2
    assert channel.queue_declare.call_count == 2
    assert channel.queue_bind.call_count == 2


def test_topology_failure_propagates() -> None:
    channel = Mock()

    channel.exchange_declare.side_effect = pika.exceptions.ChannelClosedByBroker(
        406,
        "Simulated configuration conflict",
    )

    with pytest.raises(
        pika.exceptions.ChannelClosedByBroker,
    ):
        declare_topology(channel)

    channel.queue_declare.assert_not_called()


def test_repeated_topology_declarations() -> None:
    channel = Mock()

    declare_topology(channel)

    first_declaration = list(channel.mock_calls)

    channel.reset_mock()

    declare_topology(channel)

    assert channel.mock_calls == first_declaration
