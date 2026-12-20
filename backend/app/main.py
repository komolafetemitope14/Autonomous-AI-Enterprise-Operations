"""Autonomous AI Enterprise Operations API."""

from fastapi import FastAPI

from backend.app.api.routes.health import router
from backend.app.core.config import Settings


def create_app(
    settings: Settings | None = None,
) -> FastAPI:
    """Create a configured application instance."""

    config = settings if settings is not None else Settings()

    production = config.environment == "production"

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
    )

    application.state.settings = config

    application.include_router(router)

    return application


app = create_app()
