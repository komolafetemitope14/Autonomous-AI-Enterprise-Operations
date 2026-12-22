"""Continuous background workers for enterprise incident events."""

import argparse
import logging
import signal
from collections.abc import Callable, Sequence
from enum import StrEnum
from math import isfinite
from time import monotonic, sleep
from types import FrameType

from backend.app.core.config import Settings
from backend.app.core.database import Database
from backend.app.core.messaging import RabbitMQ, RabbitMQSettings
from backend.app.core.topology import initialize_topology
from backend.app.messaging.consumer import (
    ConsumerOutcome,
    EventConsumer,
)
from backend.app.messaging.dispatcher import (
    DispatchOutcome,
    OutboxDispatcher,
)
from backend.app.messaging.processor import TransactionalEventProcessor
from backend.app.messaging.publisher import EventPublisher
from backend.app.messaging.retry_policy import PersistentRetryPolicy
from backend.app.services.investigation import queue_investigation

logger = logging.getLogger(__name__)


class WorkerRole(StrEnum):
    """Supported background worker responsibilities."""

    DISPATCHER = "dispatcher"
    CONSUMER = "consumer"


class WorkerUnavailableError(RuntimeError):
    """The worker exceeded its consecutive failure limit."""


class WorkerStop:
    """Cooperative shutdown controller for a worker."""

    def __init__(self) -> None:
        self._requested = False

    def request(self) -> None:
        """Request a graceful shutdown."""

        self._requested = True

    def is_set(self) -> bool:
        """Return whether shutdown has been requested."""

        return self._requested

    def wait(self, seconds: float) -> None:
        """Wait while periodically checking for shutdown."""

        deadline = monotonic() + seconds

        while not self.is_set():
            remaining = deadline - monotonic()

            if remaining <= 0:
                return

            sleep(min(remaining, 0.1))


type WorkerStep = Callable[
    [],
    DispatchOutcome | ConsumerOutcome,
]


def validate_worker_settings(
    poll_seconds: float,
    max_consecutive_errors: int,
) -> None:
    """Validate worker runtime configuration."""

    if not isfinite(poll_seconds) or not 0 < poll_seconds <= 30:
        raise ValueError("Poll interval must be greater than 0 and at most 30 seconds.")

    if not 1 <= max_consecutive_errors <= 10:
        raise ValueError("Maximum consecutive errors must be between 1 and 10.")


def run_worker(
    step: WorkerStep,
    stop: WorkerStop,
    *,
    poll_seconds: float = 1.0,
    max_consecutive_errors: int = 5,
) -> None:
    """Continuously execute work with controlled polling."""

    validate_worker_settings(
        poll_seconds,
        max_consecutive_errors,
    )

    consecutive_errors = 0

    while not stop.is_set():
        try:
            outcome = step()

        except Exception as error:  # noqa: BLE001
            consecutive_errors += 1

            logger.warning(
                "Worker iteration failed (%s); consecutive errors: %d",
                type(error).__name__,
                consecutive_errors,
            )

            if consecutive_errors >= max_consecutive_errors:
                raise WorkerUnavailableError(
                    "Worker stopped after too many consecutive errors."
                ) from None

            delay = min(
                float(2 ** (consecutive_errors - 1)),
                30.0,
            )

            logger.warning(
                "Waiting %.1f seconds before the next attempt.",
                delay,
            )

            stop.wait(delay)

            continue

        consecutive_errors = 0

        if outcome not in (
            DispatchOutcome.EMPTY,
            ConsumerOutcome.EMPTY,
            ConsumerOutcome.DEFERRED,
        ):
            logger.info(
                "Worker outcome: %s",
                outcome.value,
            )

        if outcome in (
            DispatchOutcome.EMPTY,
            DispatchOutcome.RETRY_SCHEDULED,
            ConsumerOutcome.EMPTY,
            ConsumerOutcome.DEFERRED,
            ConsumerOutcome.RETRY_SCHEDULED,
        ):
            stop.wait(poll_seconds)


def build_step(
    role: WorkerRole,
    database: Database,
    broker: RabbitMQ,
) -> WorkerStep:
    """Connect a worker role to its application components."""

    if role == WorkerRole.DISPATCHER:
        publisher = EventPublisher(broker)

        dispatcher = OutboxDispatcher(
            database,
            publisher,
        )

        return dispatcher.dispatch_one

    processor = TransactionalEventProcessor(
        database,
        queue_investigation,
    )

    retry_policy = PersistentRetryPolicy(database)

    consumer = EventConsumer(
        broker,
        processor,
        retry_policy=retry_policy,
    )

    return consumer.consume_one


def main(
    argv: Sequence[str] | None = None,
) -> int:
    """Start the selected background worker."""

    parser = argparse.ArgumentParser(
        description="Enterprise operations background worker."
    )

    parser.add_argument(
        "role",
        choices=[role.value for role in WorkerRole],
    )

    parser.add_argument(
        "--poll-seconds",
        type=float,
        default=1.0,
    )

    parser.add_argument(
        "--max-consecutive-errors",
        type=int,
        default=5,
    )

    args = parser.parse_args(argv)

    try:
        validate_worker_settings(
            args.poll_seconds,
            args.max_consecutive_errors,
        )

    except ValueError as error:
        parser.error(str(error))

    role = WorkerRole(args.role)

    logging.basicConfig(
        level=logging.INFO,
        format=("%(asctime)s %(levelname)s %(name)s %(message)s"),
    )

    logging.getLogger("pika").setLevel(logging.WARNING)

    stop = WorkerStop()

    def request_shutdown(
        _signum: int,
        _frame: FrameType | None,
    ) -> None:

        stop.request()

    signal.signal(
        signal.SIGINT,
        request_shutdown,
    )

    signal.signal(
        signal.SIGTERM,
        request_shutdown,
    )

    database: Database | None = None

    try:
        logger.info(
            "Starting %s worker.",
            role.value,
        )

        database = Database.from_settings(Settings())

        broker = RabbitMQ(RabbitMQSettings())

        initialize_topology(broker)

        step = build_step(
            role,
            database,
            broker,
        )

        run_worker(
            step,
            stop,
            poll_seconds=args.poll_seconds,
            max_consecutive_errors=args.max_consecutive_errors,
        )

        return 0

    except Exception as error:  # noqa: BLE001
        logger.error(
            "%s worker stopped with error: %s",
            role.value,
            type(error).__name__,
        )

        return 1

    finally:
        if database is not None:
            database.close()

        logger.info(
            "%s worker stopped.",
            role.value,
        )


if __name__ == "__main__":
    raise SystemExit(main())
