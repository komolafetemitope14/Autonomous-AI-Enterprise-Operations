"""Tests for persistent consumer failure records."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.database import Base
from backend.app.models import (
    ConsumerFailure,
    Incident,
)


@pytest.fixture
def session() -> Iterator[Session]:
    """Create an isolated database."""

    engine = create_engine("sqlite:///:memory:")

    try:
        Base.metadata.create_all(engine)

        with Session(engine) as database_session:
            yield database_session

    finally:
        engine.dispose()


def make_failure() -> ConsumerFailure:
    """Create a scheduled consumer failure record."""

    return ConsumerFailure(
        event_id=uuid4(),
        incident_id=uuid4(),
        event_type="incident.created",
        event_version="1.0",
        next_attempt_at=(datetime.now(UTC) + timedelta(seconds=10)),
        last_error_code="RuntimeError",
    )


def test_failure_table_registered() -> None:
    assert "consumer_failures" in Base.metadata.tables


def test_scheduled_failure_persistence(
    session,
) -> None:
    record = make_failure()

    identifier = record.event_id

    session.add(record)

    session.commit()

    session.expunge_all()

    restored = session.get(
        ConsumerFailure,
        identifier,
    )

    assert restored is not None

    assert restored.failure_count == 1

    assert restored.first_failed_at is not None

    assert restored.last_failed_at is not None

    assert restored.next_attempt_at is not None

    assert restored.exhausted_at is None

    # A failure may reference a missing incident.
    assert (
        session.get(
            Incident,
            restored.incident_id,
        )
        is None
    )


def test_exhausted_failure_persistence(
    session,
) -> None:
    record = make_failure()

    record.failure_count = 3

    record.next_attempt_at = None

    record.exhausted_at = datetime.now(UTC)

    identifier = record.event_id

    session.add(record)

    session.commit()

    restored = session.get(
        ConsumerFailure,
        identifier,
    )

    assert restored.failure_count == 3

    assert restored.exhausted_at is not None

    assert restored.next_attempt_at is None


@pytest.mark.parametrize(
    "failure_count",
    [0, -1],
)
def test_invalid_failure_count_rejected(
    session,
    failure_count,
) -> None:
    record = make_failure()

    record.failure_count = failure_count

    session.add(record)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


@pytest.mark.parametrize(
    "state",
    ["neither", "both"],
)
def test_invalid_retry_state_rejected(
    session,
    state,
) -> None:
    record = make_failure()

    if state == "neither":
        record.next_attempt_at = None

    else:
        record.exhausted_at = datetime.now(UTC)

    session.add(record)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


def test_duplicate_failure_identifier_rejected(
    session,
) -> None:
    first = make_failure()

    identifier = first.event_id

    session.add(first)

    session.commit()

    session.expunge_all()

    second = make_failure()

    second.event_id = identifier

    session.add(second)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


def test_failure_transaction_rollback(
    session,
) -> None:
    record = make_failure()

    identifier = record.event_id

    session.add(record)

    session.flush()

    session.rollback()

    assert (
        session.get(
            ConsumerFailure,
            identifier,
        )
        is None
    )
