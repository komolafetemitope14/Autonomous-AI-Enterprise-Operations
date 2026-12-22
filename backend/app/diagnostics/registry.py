"""Controlled registration and execution of diagnostic tools."""

from collections.abc import Callable

from pydantic import ValidationError
from pydantic_core import PydanticSerializationError

from backend.app.schemas.diagnostics import (
    TOOL_TARGETS,
    DiagnosticEvidence,
    DiagnosticTarget,
    DiagnosticToolName,
)

DiagnosticHandler = Callable[[], DiagnosticEvidence]


class DiagnosticRegistryError(RuntimeError):
    """Base exception for diagnostic registry failures."""


class DiagnosticToolNotFoundError(DiagnosticRegistryError):
    """The requested diagnostic tool is not available."""


class DuplicateDiagnosticToolError(DiagnosticRegistryError):
    """A diagnostic tool has already been registered."""


class DiagnosticExecutionError(DiagnosticRegistryError):
    """A registered diagnostic tool failed during execution."""


class DiagnosticResultError(DiagnosticRegistryError):
    """A diagnostic tool returned invalid evidence."""


class DiagnosticRegistry:
    """Registry of approved infrastructure diagnostic functions."""

    def __init__(self) -> None:
        """Initialize an empty diagnostic registry."""

        self._handlers: dict[
            DiagnosticToolName,
            DiagnosticHandler,
        ] = {}

    def register(
        self,
        name: DiagnosticToolName,
        handler: DiagnosticHandler,
    ) -> None:
        """Register an approved diagnostic function."""

        if not isinstance(name, DiagnosticToolName):
            raise TypeError("Unsupported diagnostic tool identifier")

        if not callable(handler):
            raise TypeError("Diagnostic handler must be callable")

        if name in self._handlers:
            raise DuplicateDiagnosticToolError("Diagnostic tool is already registered")

        self._handlers[name] = handler

    def available_tools(
        self,
        target: DiagnosticTarget | None = None,
    ) -> tuple[DiagnosticToolName, ...]:
        """List registered tools, optionally filtered by target."""

        if target is not None and not isinstance(
            target,
            DiagnosticTarget,
        ):
            raise TypeError("Unsupported diagnostic target")

        return tuple(
            name
            for name in DiagnosticToolName
            if name in self._handlers
            and (target is None or TOOL_TARGETS[name] == target)
        )

    def execute(
        self,
        name: DiagnosticToolName | str,
    ) -> DiagnosticEvidence:
        """Execute an approved tool and validate its evidence."""

        try:
            tool_name = DiagnosticToolName(name)

        except (TypeError, ValueError):
            raise DiagnosticToolNotFoundError(
                "Requested diagnostic tool is not available"
            ) from None

        handler = self._handlers.get(tool_name)

        if handler is None:
            raise DiagnosticToolNotFoundError(
                "Requested diagnostic tool is not available"
            )

        # Registered handlers may raise different operational
        # exceptions. Sanitize failures at this execution boundary.
        try:
            result = handler()

        except Exception:  # noqa: BLE001
            raise DiagnosticExecutionError("Diagnostic tool execution failed") from None

        if not isinstance(result, DiagnosticEvidence):
            raise DiagnosticResultError("Diagnostic tool returned an invalid result")

        try:
            evidence = DiagnosticEvidence.model_validate(
                result.model_dump(warnings=False)
            )

        except (
            ValidationError,
            PydanticSerializationError,
        ):
            raise DiagnosticResultError(
                "Diagnostic evidence failed validation"
            ) from None

        if evidence.tool != tool_name:
            raise DiagnosticResultError(
                "Diagnostic evidence does not match the requested tool"
            )

        if evidence.target != TOOL_TARGETS[tool_name]:
            raise DiagnosticResultError(
                "Diagnostic evidence does not match the expected target"
            )

        return evidence
