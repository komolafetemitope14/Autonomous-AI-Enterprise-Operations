"""RabbitMQ exchanges, queues and routing configuration."""

from pika.adapters.thread_safe_connection import Channel

from backend.app.core.messaging import (
    RabbitMQ,
    RabbitMQSettings,
)

INCIDENT_EXCHANGE = "ao.incidents"

INVESTIGATION_QUEUE = "ao.incidents.investigation"

INCIDENT_CREATED_ROUTING_KEY = "incident.created"

DEAD_LETTER_EXCHANGE = "ao.incidents.dead_letter"

DEAD_LETTER_QUEUE = "ao.incidents.investigation.dead_letter"

DEAD_LETTER_ROUTING_KEY = "incident.investigation.failed"


def declare_topology(channel: Channel) -> None:
    """Declare application exchanges, queues and bindings."""

    # Main incident exchange.
    channel.exchange_declare(
        exchange=INCIDENT_EXCHANGE,
        exchange_type="direct",
        durable=True,
        auto_delete=False,
    )

    # Exchange for rejected incident messages.
    channel.exchange_declare(
        exchange=DEAD_LETTER_EXCHANGE,
        exchange_type="direct",
        durable=True,
        auto_delete=False,
    )

    # Queue for failed messages.
    channel.queue_declare(
        queue=DEAD_LETTER_QUEUE,
        durable=True,
        exclusive=False,
        auto_delete=False,
        arguments={
            "x-queue-type": "classic",
        },
    )

    # Bind the dead letter queue.
    channel.queue_bind(
        queue=DEAD_LETTER_QUEUE,
        exchange=DEAD_LETTER_EXCHANGE,
        routing_key=DEAD_LETTER_ROUTING_KEY,
    )

    # Main incident investigation queue.
    channel.queue_declare(
        queue=INVESTIGATION_QUEUE,
        durable=True,
        exclusive=False,
        auto_delete=False,
        arguments={
            "x-queue-type": "classic",
            "x-dead-letter-exchange": DEAD_LETTER_EXCHANGE,
            "x-dead-letter-routing-key": DEAD_LETTER_ROUTING_KEY,
        },
    )

    # Bind the investigation queue.
    channel.queue_bind(
        queue=INVESTIGATION_QUEUE,
        exchange=INCIDENT_EXCHANGE,
        routing_key=INCIDENT_CREATED_ROUTING_KEY,
    )


def initialize_topology(broker: RabbitMQ) -> None:
    """Establish the connection and configure the broker."""

    with broker.channel() as channel:
        declare_topology(channel)


def main() -> None:
    """Initialize the RabbitMQ application topology."""

    broker = RabbitMQ(RabbitMQSettings())

    initialize_topology(broker)

    print("RabbitMQ topology initialized successfully.")


if __name__ == "__main__":
    main()
