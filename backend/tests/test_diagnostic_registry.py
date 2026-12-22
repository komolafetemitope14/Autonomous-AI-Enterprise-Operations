"""Tests for controlled diagnostic tool registration."""

from unittest.mock import Mock

import pytest

from backend.app.diagnostics.registry import (
    DiagnosticExecutionError,
    DiagnosticRegistry,
    DiagnosticResultError,
    DiagnosticToolNotFoundError,
    DuplicateDiagnosticToolError,
)
from backend.app.schemas.diagnostics import (
    DiagnosticEvidence,
    DiagnosticStatus,
    DiagnosticTarget,
    DiagnosticToolName,
)


def postgresql_evidence() -> DiagnosticEvidence:
    """Return synthetic PostgreSQL diagnostic evidence."""

    return DiagnosticEvidence(
        tool=DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        target=DiagnosticTarget.POSTGRESQL,
        status=DiagnosticStatus.HEALTHY,
        summary="Synthetic database check succeeded.",
        duration_ms=5.0,
        metrics={"connected": True},
    )


def rabbitmq_evidence() -> DiagnosticEvidence:
    """Return synthetic RabbitMQ diagnostic evidence."""

    return DiagnosticEvidence(
        tool=DiagnosticToolName.RABBITMQ_QUEUE_HEALTH,
        target=DiagnosticTarget.RABBITMQ,
        status=DiagnosticStatus.HEALTHY,
        summary="Synthetic queue check succeeded.",
        duration_ms=8.0,
        metrics={"message_count": 0},
    )


def test_empty_registry() -> None:
    registry = DiagnosticRegistry()

    assert registry.available_tools() == ()


def test_register_diagnostic_tool() -> None:
    registry = DiagnosticRegistry()

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        postgresql_evidence,
    )

    assert registry.available_tools() == (DiagnosticToolName.POSTGRESQL_CONNECTIVITY,)


def test_execute_registered_tool() -> None:
    registry = DiagnosticRegistry()

    handler = Mock(return_value=postgresql_evidence())

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        handler,
    )

    result = registry.execute(DiagnosticToolName.POSTGRESQL_CONNECTIVITY)

    handler.assert_called_once_with()

    assert result.status == DiagnosticStatus.HEALTHY
    assert result.metrics["connected"] is True


def test_execute_using_tool_name() -> None:
    registry = DiagnosticRegistry()

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        postgresql_evidence,
    )

    result = registry.execute("postgresql.connectivity")

    assert result.target == DiagnosticTarget.POSTGRESQL


def test_duplicate_registration_rejected() -> None:
    registry = DiagnosticRegistry()

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        postgresql_evidence,
    )

    with pytest.raises(DuplicateDiagnosticToolError):
        registry.register(
            DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
            postgresql_evidence,
        )


def test_invalid_registration_rejected() -> None:
    registry = DiagnosticRegistry()

    with pytest.raises(
        TypeError,
        match="Unsupported diagnostic tool identifier",
    ):
        registry.register(
            "unknown.tool",
            postgresql_evidence,
        )


def test_non_callable_handler_rejected() -> None:
    registry = DiagnosticRegistry()

    with pytest.raises(
        TypeError,
        match="Diagnostic handler must be callable",
    ):
        registry.register(
            DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
            None,
        )


def test_unregistered_tool_rejected() -> None:
    registry = DiagnosticRegistry()

    with pytest.raises(DiagnosticToolNotFoundError):
        registry.execute(DiagnosticToolName.POSTGRESQL_CONNECTIVITY)


def test_unknown_tool_rejected() -> None:
    registry = DiagnosticRegistry()

    with pytest.raises(DiagnosticToolNotFoundError):
        registry.execute("unknown.tool")


def test_unknown_tool_does_not_execute_handler() -> None:
    registry = DiagnosticRegistry()

    handler = Mock(return_value=postgresql_evidence())

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        handler,
    )

    with pytest.raises(DiagnosticToolNotFoundError):
        registry.execute("arbitrary.command")

    handler.assert_not_called()


def test_filter_tools_by_target() -> None:
    registry = DiagnosticRegistry()

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        postgresql_evidence,
    )

    registry.register(
        DiagnosticToolName.RABBITMQ_QUEUE_HEALTH,
        rabbitmq_evidence,
    )

    assert registry.available_tools(DiagnosticTarget.POSTGRESQL) == (
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
    )

    assert registry.available_tools(DiagnosticTarget.RABBITMQ) == (
        DiagnosticToolName.RABBITMQ_QUEUE_HEALTH,
    )

    assert registry.available_tools(DiagnosticTarget.API) == ()


def test_invalid_target_filter_rejected() -> None:
    registry = DiagnosticRegistry()

    with pytest.raises(
        TypeError,
        match="Unsupported diagnostic target",
    ):
        registry.available_tools("unknown-service")


def test_execution_error_is_sanitized() -> None:
    registry = DiagnosticRegistry()

    handler = Mock(
        side_effect=RuntimeError("Synthetic sensitive connection information")
    )

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        handler,
    )

    with pytest.raises(DiagnosticExecutionError) as captured:
        registry.execute(DiagnosticToolName.POSTGRESQL_CONNECTIVITY)

    assert str(captured.value) == ("Diagnostic tool execution failed")

    assert "sensitive" not in str(captured.value)

    assert captured.value.__suppress_context__ is True


def test_invalid_result_type_rejected() -> None:
    registry = DiagnosticRegistry()

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        Mock(return_value={"status": "healthy"}),
    )

    with pytest.raises(DiagnosticResultError):
        registry.execute(DiagnosticToolName.POSTGRESQL_CONNECTIVITY)


def test_incorrect_tool_evidence_rejected() -> None:
    registry = DiagnosticRegistry()

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        rabbitmq_evidence,
    )

    with pytest.raises(
        DiagnosticResultError,
        match="does not match the requested tool",
    ):
        registry.execute(DiagnosticToolName.POSTGRESQL_CONNECTIVITY)


def test_evidence_revalidated_after_execution() -> None:
    registry = DiagnosticRegistry()

    invalid_evidence = postgresql_evidence().model_copy(update={"duration_ms": -5.0})

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        Mock(return_value=invalid_evidence),
    )

    with pytest.raises(
        DiagnosticResultError,
        match="failed validation",
    ):
        registry.execute(DiagnosticToolName.POSTGRESQL_CONNECTIVITY)


def test_returned_evidence_is_independent() -> None:
    registry = DiagnosticRegistry()

    original = postgresql_evidence()

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        Mock(return_value=original),
    )

    result = registry.execute(DiagnosticToolName.POSTGRESQL_CONNECTIVITY)

    assert result == original
    assert result is not original

    result.metrics["connected"] = False

    assert original.metrics["connected"] is True


def test_unavailable_status_is_valid_evidence() -> None:
    registry = DiagnosticRegistry()

    evidence = postgresql_evidence().model_copy(
        update={
            "status": DiagnosticStatus.UNAVAILABLE,
            "summary": "Synthetic connectivity failure.",
            "metrics": {"connected": False},
        }
    )

    registry.register(
        DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        Mock(return_value=evidence),
    )

    result = registry.execute(DiagnosticToolName.POSTGRESQL_CONNECTIVITY)

    assert result.status == DiagnosticStatus.UNAVAILABLE

    assert result.metrics["connected"] is False
