import uvicorn
from fastapi import FastAPI

from datasheet_agent.api.health import router as health_router
from datasheet_agent.config import Settings, get_settings
from datasheet_agent.errors import register_error_handlers
from datasheet_agent.observability import configure_logging, register_request_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)
    app = FastAPI(
        title="Datasheet Agent",
        version=resolved_settings.app_version,
    )
    app.state.settings = resolved_settings
    register_request_logging(app)
    register_error_handlers(app)
    app.include_router(health_router)
    return app


app = create_app()


def run() -> None:
    settings = get_settings()
    uvicorn.run(
        "datasheet_agent.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.environment == "development",
    )
