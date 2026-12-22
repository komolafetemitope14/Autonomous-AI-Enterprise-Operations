"""Read only diagnostics for RabbitMQ application queues."""

from time import perf_counter

from pika.exceptions import AMQPError, ChannelClosedByBroker
from pika.spec import Queue

from backend.app.core.messaging import (
    RabbitMQ,
    RabbitMQUnavailableError,
)
from backend.app.core.topology import (
    DEAD_LETTER_QUEUE,
    INVESTIGATION_QUEUE,
)
from backend.app.schemas.diagnostics import (
    DiagnosticEvidence,
    DiagnosticStatus,
    DiagnosticTarget,
    DiagnosticToolName,
)


def _inspect_queue(
    broker: RabbitMQ,
    queue_name: str,
    prefix: str,
    metrics: dict[str, int | bool],
) -> None:
    """Inspect an existing queue using a temporary channel."""

    inspection_key = f"{prefix}_inspection_successful"
    exists_key = f"{prefix}_queue_exists"

    metrics[inspection_key] = False

    try:
        with broker.channel() as channel:
            metrics["amqp_channel_opened"] = True

            try:
                response = channel.queue_declare(
                    queue=queue_name,
                    passive=True,
                    timeout=3,
                )

            except ChannelClosedByBroker as error:
                if error.reply_code == 404:
                    metrics[exists_key] = False

                return

            method = getattr(response, "method", None)

            if not isinstance(method, Queue.DeclareOk):
                return

            if method.queue != queue_name:
                return

            ready = method.message_count
            consumers = method.consumer_count

            if type(ready) is not int:
                return

            if type(consumers) is not int:
                return

            if ready < 0 or consumers < 0:
                return

            metrics[exists_key] = True

            metrics[f"{prefix}_ready_messages"] = ready

            metrics[f"{prefix}_consumer_count"] = consumers

            metrics[inspection_key] = True

    except (
        RabbitMQUnavailableError,
        AMQPError,
        OSError,
    ):
        metrics[inspection_key] = False


def check_rabbitmq(
    broker: RabbitMQ,
) -> DiagnosticEvidence:
    """Inspect application queues without changing their contents."""

    started_at = perf_counter()

    metrics: dict[str, int | bool] = {
        "amqp_channel_opened": False,
    }

    _inspect_queue(
        broker,
        INVESTIGATION_QUEUE,
        "investigation",
        metrics,
    )

    _inspect_queue(
        broker,
        DEAD_LETTER_QUEUE,
        "dead_letter",
        metrics,
    )

    if not metrics["amqp_channel_opened"]:
        status = DiagnosticStatus.UNAVAILABLE

        summary = "An AMQP diagnostic channel could not be opened."

    elif (
        metrics.get("investigation_queue_exists") is False
        or metrics.get("dead_letter_queue_exists") is False
    ):
        status = DiagnosticStatus.DEGRADED

        summary = "An expected RabbitMQ application queue is missing."

    elif metrics.get("dead_letter_ready_messages", 0) > 0:
        status = DiagnosticStatus.DEGRADED

        summary = "The dead letter queue contains messages requiring investigation."

    elif not (
        metrics.get("investigation_inspection_successful")
        and metrics.get("dead_letter_inspection_successful")
    ):
        status = DiagnosticStatus.UNKNOWN

        summary = "RabbitMQ queue inspection could not be completed."

    else:
        status = DiagnosticStatus.HEALTHY

        summary = (
            "Both application queues were inspected successfully. "
            "No ready dead letter messages were observed."
        )

    return DiagnosticEvidence(
        tool=DiagnosticToolName.RABBITMQ_QUEUE_HEALTH,
        target=DiagnosticTarget.RABBITMQ,
        status=status,
        summary=summary,
        duration_ms=round(
            (perf_counter() - started_at) * 1000,
            3,
        ),
        metrics=metrics,
    )
