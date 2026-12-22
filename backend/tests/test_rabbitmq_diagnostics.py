"""Tests for read only RabbitMQ queue diagnostics."""

from unittest.mock import MagicMock, Mock, call

import pytest
from pika import frame, spec
from pika.exceptions import ChannelClosedByBroker

from backend.app.core.messaging import (
    RabbitMQ,
    RabbitMQUnavailableError,
)
from backend.app.core.topology import (
    DEAD_LETTER_QUEUE,
    INVESTIGATION_QUEUE,
)
from backend.app.diagnostics.rabbitmq import check_rabbitmq
from backend.app.diagnostics.registry import DiagnosticRegistry
from backend.app.schemas.diagnostics import (
    DiagnosticStatus,
    DiagnosticTarget,
    DiagnosticToolName,
)


def queue_response(
    queue_name: str,
    ready: int = 0,
    consumers: int = 0,
):
    """Construct a synthetic RabbitMQ queue response."""

    return frame.Method(
        1,
        spec.Queue.DeclareOk(
            queue=queue_name,
            message_count=ready,
            consumer_count=consumers,
        ),
    )


@pytest.fixture
def broker_mock():
    """Create a broker with two independent diagnostic channels."""

    broker = Mock(spec=RabbitMQ)

    investigation_context = MagicMock()
    dead_letter_context = MagicMock()

    investigation_channel = investigation_context.__enter__.return_value

    dead_letter_channel = dead_letter_context.__enter__.return_value

    investigation_channel.queue_declare.return_value = queue_response(
        INVESTIGATION_QUEUE
    )

    dead_letter_channel.queue_declare.return_value = queue_response(DEAD_LETTER_QUEUE)

    broker.channel.side_effect = [
        investigation_context,
        dead_letter_context,
    ]

    return (
        broker,
        investigation_context,
        dead_letter_context,
    )


def test_successful_rabbitmq_diagnostic(
    broker_mock,
) -> None:
    broker, _, _ = broker_mock

    evidence = check_rabbitmq(broker)

    assert evidence.status == DiagnosticStatus.HEALTHY

    assert evidence.target == DiagnosticTarget.RABBITMQ

    assert evidence.tool == (DiagnosticToolName.RABBITMQ_QUEUE_HEALTH)

    assert evidence.metrics["amqp_channel_opened"] is True

    assert evidence.metrics["investigation_queue_exists"] is True

    assert evidence.metrics["dead_letter_queue_exists"] is True

    assert evidence.duration_ms >= 0


def test_only_passive_queue_checks_executed(
    broker_mock,
) -> None:
    broker, investigation, dead_letter = broker_mock

    check_rabbitmq(broker)

    assert investigation.__enter__.return_value.method_calls == [
        call.queue_declare(
            queue=INVESTIGATION_QUEUE,
            passive=True,
            timeout=3,
        )
    ]

    assert dead_letter.__enter__.return_value.method_calls == [
        call.queue_declare(
            queue=DEAD_LETTER_QUEUE,
            passive=True,
            timeout=3,
        )
    ]


def test_independent_channel_lifecycle(
    broker_mock,
) -> None:
    broker, investigation, dead_letter = broker_mock

    check_rabbitmq(broker)

    assert broker.channel.call_count == 2

    investigation.__exit__.assert_called_once()

    dead_letter.__exit__.assert_called_once()


def test_rabbitmq_queue_metrics(
    broker_mock,
) -> None:
    broker, investigation, _ = broker_mock

    channel = investigation.__enter__.return_value

    channel.queue_declare.return_value = queue_response(
        INVESTIGATION_QUEUE,
        ready=12,
        consumers=2,
    )

    evidence = check_rabbitmq(broker)

    assert evidence.metrics["investigation_ready_messages"] == 12

    assert evidence.metrics["investigation_consumer_count"] == 2


def test_polling_worker_may_have_no_registered_consumers(
    broker_mock,
) -> None:
    broker, investigation, _ = broker_mock

    channel = investigation.__enter__.return_value

    channel.queue_declare.return_value = queue_response(
        INVESTIGATION_QUEUE,
        ready=5,
        consumers=0,
    )

    evidence = check_rabbitmq(broker)

    assert evidence.status == DiagnosticStatus.HEALTHY

    assert evidence.metrics["investigation_consumer_count"] == 0


def test_dead_letter_messages_detected(
    broker_mock,
) -> None:
    broker, _, dead_letter = broker_mock

    channel = dead_letter.__enter__.return_value

    channel.queue_declare.return_value = queue_response(
        DEAD_LETTER_QUEUE,
        ready=3,
    )

    evidence = check_rabbitmq(broker)

    assert evidence.status == DiagnosticStatus.DEGRADED

    assert evidence.metrics["dead_letter_ready_messages"] == 3


def test_missing_investigation_queue(
    broker_mock,
) -> None:
    broker, investigation, _ = broker_mock

    channel = investigation.__enter__.return_value

    channel.queue_declare.side_effect = ChannelClosedByBroker(
        404,
        "Synthetic queue not found",
    )

    evidence = check_rabbitmq(broker)

    assert evidence.status == DiagnosticStatus.DEGRADED

    assert evidence.metrics["investigation_queue_exists"] is False

    assert evidence.metrics["dead_letter_queue_exists"] is True


def test_broker_unavailable(
    broker_mock,
) -> None:
    broker, _, _ = broker_mock

    broker.channel.side_effect = RabbitMQUnavailableError(
        "Synthetic sensitive connection information"
    )

    evidence = check_rabbitmq(broker)

    assert evidence.status == DiagnosticStatus.UNAVAILABLE

    assert evidence.metrics["amqp_channel_opened"] is False

    assert "sensitive" not in evidence.model_dump_json()


def test_partial_queue_inspection(
    broker_mock,
) -> None:
    broker, _, dead_letter = broker_mock

    channel = dead_letter.__enter__.return_value

    channel.queue_declare.side_effect = TimeoutError("Synthetic diagnostic timeout")

    evidence = check_rabbitmq(broker)

    assert evidence.status == DiagnosticStatus.UNKNOWN

    assert evidence.metrics["investigation_inspection_successful"] is True

    assert evidence.metrics["dead_letter_inspection_successful"] is False


def test_permission_error_is_not_missing_queue(
    broker_mock,
) -> None:
    broker, investigation, _ = broker_mock

    channel = investigation.__enter__.return_value

    channel.queue_declare.side_effect = ChannelClosedByBroker(
        403,
        "Synthetic permission failure",
    )

    evidence = check_rabbitmq(broker)

    assert evidence.status == DiagnosticStatus.UNKNOWN

    assert "investigation_queue_exists" not in (evidence.metrics)


def test_invalid_queue_response(
    broker_mock,
) -> None:
    broker, investigation, _ = broker_mock

    channel = investigation.__enter__.return_value

    channel.queue_declare.return_value = None

    evidence = check_rabbitmq(broker)

    assert evidence.status == DiagnosticStatus.UNKNOWN


def test_incorrect_queue_response(
    broker_mock,
) -> None:
    broker, investigation, _ = broker_mock

    channel = investigation.__enter__.return_value

    channel.queue_declare.return_value = queue_response(DEAD_LETTER_QUEUE)

    evidence = check_rabbitmq(broker)

    assert evidence.status == DiagnosticStatus.UNKNOWN


def test_rabbitmq_registry_integration(
    broker_mock,
) -> None:
    broker, _, _ = broker_mock

    registry = DiagnosticRegistry()

    registry.register(
        DiagnosticToolName.RABBITMQ_QUEUE_HEALTH,
        lambda: check_rabbitmq(broker),
    )

    evidence = registry.execute("rabbitmq.queue_health")

    assert evidence.status == DiagnosticStatus.HEALTHY

    assert evidence.metrics["dead_letter_ready_messages"] == 0
