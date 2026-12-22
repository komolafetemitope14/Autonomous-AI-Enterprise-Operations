"""Tests for continuous background worker execution."""

from unittest.mock import Mock, call

import pytest

from backend.app.messaging.consumer import ConsumerOutcome
from backend.app.messaging.dispatcher import DispatchOutcome
from backend.app.messaging.worker import (
    WorkerStop,
    WorkerUnavailableError,
    run_worker,
)


def test_stopped_worker_does_not_execute() -> None:

    stop = WorkerStop()

    stop.request()

    step = Mock()

    run_worker(step, stop)

    step.assert_not_called()


def test_successful_work_continues_without_waiting(
    monkeypatch,
) -> None:

    stop = WorkerStop()

    wait = Mock()

    monkeypatch.setattr(
        stop,
        "wait",
        wait,
    )

    def complete_work():

        stop.request()

        return DispatchOutcome.PUBLISHED

    step = Mock(
        side_effect=[
            DispatchOutcome.PUBLISHED,
            complete_work,
        ]
    )

    step.side_effect = None

    outcomes = iter(
        [
            DispatchOutcome.PUBLISHED,
            DispatchOutcome.PUBLISHED,
        ]
    )

    def execute():

        outcome = next(outcomes)

        if step.call_count == 2:
            stop.request()

        return outcome

    step.side_effect = execute

    run_worker(step, stop)

    assert step.call_count == 2

    wait.assert_not_called()


@pytest.mark.parametrize(
    "outcome",
    [
        DispatchOutcome.EMPTY,
        DispatchOutcome.RETRY_SCHEDULED,
        ConsumerOutcome.EMPTY,
        ConsumerOutcome.DEFERRED,
        ConsumerOutcome.RETRY_SCHEDULED,
    ],
)
def test_idle_and_retry_outcomes_wait(
    monkeypatch,
    outcome,
) -> None:

    stop = WorkerStop()

    def request_stop(_seconds):

        stop.request()

    wait = Mock(side_effect=request_stop)

    monkeypatch.setattr(
        stop,
        "wait",
        wait,
    )

    step = Mock(return_value=outcome)

    run_worker(
        step,
        stop,
        poll_seconds=0.5,
    )

    step.assert_called_once_with()

    wait.assert_called_once_with(0.5)


def test_error_backoff_resets_after_success(
    monkeypatch,
    caplog,
) -> None:

    stop = WorkerStop()

    waits = []

    def record_wait(seconds):

        waits.append(seconds)

        if len(waits) == 4:
            stop.request()

    monkeypatch.setattr(
        stop,
        "wait",
        record_wait,
    )

    step = Mock(
        side_effect=[
            RuntimeError("synthetic private error"),
            RuntimeError("synthetic private error"),
            DispatchOutcome.PUBLISHED,
            RuntimeError("synthetic private error"),
            DispatchOutcome.EMPTY,
        ]
    )

    run_worker(
        step,
        stop,
        poll_seconds=0.5,
    )

    assert waits == [
        1.0,
        2.0,
        1.0,
        0.5,
    ]

    assert step.call_count == 5

    assert "RuntimeError" in caplog.text

    assert "synthetic private error" not in caplog.text


def test_worker_stops_after_error_limit(
    monkeypatch,
) -> None:

    stop = WorkerStop()

    wait = Mock()

    monkeypatch.setattr(
        stop,
        "wait",
        wait,
    )

    step = Mock(side_effect=RuntimeError("Simulated worker failure"))

    with pytest.raises(
        WorkerUnavailableError,
        match="consecutive errors",
    ):
        run_worker(
            step,
            stop,
            max_consecutive_errors=3,
        )

    assert step.call_count == 3

    assert wait.call_args_list == [
        call(1.0),
        call(2.0),
    ]


def test_shutdown_during_error_backoff(
    monkeypatch,
) -> None:

    stop = WorkerStop()

    def request_stop(_seconds):

        stop.request()

    wait = Mock(side_effect=request_stop)

    monkeypatch.setattr(
        stop,
        "wait",
        wait,
    )

    step = Mock(side_effect=RuntimeError("Temporary worker failure"))

    run_worker(step, stop)

    step.assert_called_once_with()

    wait.assert_called_once_with(1.0)


@pytest.mark.parametrize(
    "poll_seconds",
    [
        0.0,
        -1.0,
        float("inf"),
        float("nan"),
        31.0,
    ],
)
def test_invalid_poll_interval_rejected(
    poll_seconds,
) -> None:

    stop = WorkerStop()

    step = Mock()

    with pytest.raises(
        ValueError,
        match="Poll interval",
    ):
        run_worker(
            step,
            stop,
            poll_seconds=poll_seconds,
        )

    step.assert_not_called()


@pytest.mark.parametrize(
    "max_errors",
    [0, 11],
)
def test_invalid_error_limit_rejected(
    max_errors,
) -> None:

    stop = WorkerStop()

    step = Mock()

    with pytest.raises(
        ValueError,
        match="Maximum consecutive errors",
    ):
        run_worker(
            step,
            stop,
            max_consecutive_errors=max_errors,
        )

    step.assert_not_called()


def test_requested_stop_does_not_sleep(
    monkeypatch,
) -> None:

    stop = WorkerStop()

    sleep = Mock()

    monkeypatch.setattr(
        "backend.app.messaging.worker.sleep",
        sleep,
    )

    stop.request()

    stop.wait(30.0)

    assert stop.is_set()

    sleep.assert_not_called()
