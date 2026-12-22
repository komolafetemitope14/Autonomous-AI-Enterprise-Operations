"""Read only PostgreSQL connectivity diagnostics."""

from time import perf_counter

import psycopg

from backend.app.core.config import Settings
from backend.app.schemas.diagnostics import (
    DiagnosticEvidence,
    DiagnosticStatus,
    DiagnosticTarget,
    DiagnosticToolName,
)


def _create_evidence(
    status: DiagnosticStatus,
    summary: str,
    started_at: float,
    metrics: dict[str, bool],
) -> DiagnosticEvidence:
    """Build validated evidence for the PostgreSQL check."""

    return DiagnosticEvidence(
        tool=DiagnosticToolName.POSTGRESQL_CONNECTIVITY,
        target=DiagnosticTarget.POSTGRESQL,
        status=status,
        summary=summary,
        duration_ms=round(
            (perf_counter() - started_at) * 1000,
            3,
        ),
        metrics=metrics,
    )


def check_postgresql(
    settings: Settings,
) -> DiagnosticEvidence:
    """Check PostgreSQL connectivity using a read only session."""

    started_at = perf_counter()

    metrics: dict[str, bool] = {}

    password = settings.db_password

    if password is None or not password.get_secret_value():
        return _create_evidence(
            DiagnosticStatus.UNKNOWN,
            "Database diagnostic credentials are not configured.",
            started_at,
            metrics,
        )

    metrics["connection_successful"] = False

    try:
        with psycopg.connect(
            host=settings.db_host,
            port=settings.db_port,
            dbname=settings.db_name,
            user=settings.db_user,
            password=password.get_secret_value(),
            connect_timeout=3,
            application_name="ao_diagnostics",
            autocommit=True,
            options=(
                "-c default_transaction_read_only=on "
                "-c statement_timeout=3000 "
                "-c lock_timeout=1000"
            ),
        ) as connection:
            metrics["connection_successful"] = True

            with connection.cursor() as cursor:
                cursor.execute("SHOW transaction_read_only")

                read_only_result = cursor.fetchone()

                if read_only_result == ("on",):
                    metrics["transaction_read_only"] = True

                    cursor.execute("SELECT 1")

                    metrics["query_successful"] = cursor.fetchone() == (1,)

                elif read_only_result == ("off",):
                    metrics["transaction_read_only"] = False

    except psycopg.OperationalError:
        if metrics["connection_successful"]:
            return _create_evidence(
                DiagnosticStatus.DEGRADED,
                "Database connected but the diagnostic operation could not complete.",
                started_at,
                metrics,
            )

        return _create_evidence(
            DiagnosticStatus.UNAVAILABLE,
            "Database connection could not be established.",
            started_at,
            metrics,
        )

    except psycopg.Error:
        return _create_evidence(
            DiagnosticStatus.UNKNOWN,
            "Database diagnostic encountered an error.",
            started_at,
            metrics,
        )

    if not metrics.get("transaction_read_only"):
        return _create_evidence(
            DiagnosticStatus.UNKNOWN,
            "Read only database session could not be verified.",
            started_at,
            metrics,
        )

    if not metrics.get("query_successful"):
        return _create_evidence(
            DiagnosticStatus.DEGRADED,
            "Database diagnostic query returned an unexpected result.",
            started_at,
            metrics,
        )

    return _create_evidence(
        DiagnosticStatus.HEALTHY,
        "Database connectivity and read only query checks succeeded.",
        started_at,
        metrics,
    )
