"""Autonomous AI Enterprise Operations API."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import (
    InterfaceError,
    OperationalError,
    SQLAlchemyError,
    TimeoutError,
)

from backend.app.api.routes.health import router as health_router
from backend.app.api.routes.incidents import router as incident_router
from backend.app.core.config import Settings
from backend.app.core.database import Database

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    database: Database | None = None,
) -> FastAPI:
    """Create a configured application instance."""

    config = settings if settings is not None else Settings()

    production = config.environment == "production"

    @asynccontextmanager
    async def lifespan(
        application: FastAPI,
    ) -> AsyncIterator[None]:
        """Manage application database resources."""

        active_database = database

        if (
            active_database is None
            and config.db_password is not None
            and config.db_password.get_secret_value()
        ):
            active_database = Database.from_settings(config)

        application.state.database = active_database

        try:
            yield

        finally:
            if database is None and active_database is not None:
                active_database.close()

            application.state.database = None

    application = FastAPI(
        title=config.service_name,
        version=config.version,
        debug=config.debug and not production,
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
        description=(
            "Event-driven autonomous AI platform for enterprise "
            "incident investigation and resolution."
        ),
        lifespan=lifespan,
    )

    application.state.settings = config
    application.state.database = None

    @application.exception_handler(SQLAlchemyError)
    async def database_error_handler(
        request: Request,
        exc: SQLAlchemyError,
    ) -> JSONResponse:
        """Return sanitized database errors."""

        logger.error(
            "Database operation failed: %s",
            type(exc).__name__,
        )

        if isinstance(
            exc,
            (
                OperationalError,
                InterfaceError,
                TimeoutError,
            ),
        ):
            return JSONResponse(
                status_code=503,
                content={"detail": "Database service is unavailable."},
            )

        return JSONResponse(
            status_code=500,
            content={"detail": "An internal database error occurred."},
        )

    application.include_router(health_router)
    application.include_router(incident_router)

    return application


app = create_app()
