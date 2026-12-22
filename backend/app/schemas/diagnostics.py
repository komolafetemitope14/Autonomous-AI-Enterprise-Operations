"""Validated evidence produced by infrastructure diagnostic tools."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import uuid4

from pydantic import (
    UUID4,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    field_validator,
    model_validator,
)


class DiagnosticStatus(StrEnum):
    """Supported diagnostic outcomes."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


class DiagnosticTarget(StrEnum):
    """Infrastructure services supported by the platform."""

    POSTGRESQL = "postgresql"
    RABBITMQ = "rabbitmq"
    API = "api"


class DiagnosticToolName(StrEnum):
    """Registered infrastructure diagnostic tool identifiers."""

    POSTGRESQL_CONNECTIVITY = "postgresql.connectivity"
    RABBITMQ_QUEUE_HEALTH = "rabbitmq.queue_health"
    API_HEALTH = "api.health"


TOOL_TARGETS: dict[DiagnosticToolName, DiagnosticTarget] = {
    DiagnosticToolName.POSTGRESQL_CONNECTIVITY: (DiagnosticTarget.POSTGRESQL),
    DiagnosticToolName.RABBITMQ_QUEUE_HEALTH: (DiagnosticTarget.RABBITMQ),
    DiagnosticToolName.API_HEALTH: DiagnosticTarget.API,
}


MetricName = Annotated[
    str,
    StringConstraints(
        pattern=r"^[a-z][a-z0-9_]{0,63}$",
    ),
]

MetricValue = (
    StrictBool
    | StrictInt
    | Annotated[
        float,
        Field(strict=True, allow_inf_nan=False),
    ]
)

EvidenceSummary = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300,
    ),
]


class DiagnosticEvidence(BaseModel):
    """Structured evidence from one diagnostic tool execution."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: UUID4 = Field(default_factory=uuid4)

    tool: DiagnosticToolName

    target: DiagnosticTarget

    status: DiagnosticStatus

    summary: EvidenceSummary

    observed_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))

    duration_ms: float = Field(
        ge=0,
        strict=True,
        allow_inf_nan=False,
    )

    metrics: dict[MetricName, MetricValue] = Field(
        default_factory=dict,
        max_length=20,
    )

    @field_validator("observed_at")
    @classmethod
    def normalize_timestamp(
        cls,
        value: datetime,
    ) -> datetime:
        """Normalize observation timestamps to UTC."""

        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_tool_target(self) -> Self:
        """Ensure that a tool reports on its assigned service."""

        expected_target = TOOL_TARGETS[self.tool]

        if self.target != expected_target:
            raise ValueError("Diagnostic tool does not match its target")

        return self
