from __future__ import annotations

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI

from app.api.routes_chat import router as chat_router
from app.api.routes_events import router as events_router
from app.api.routes_orchestrate import router as orchestrate_router
from app.api.routes_recommend import router as recommend_router
from app.api.routes_style import router as style_router
from app.api.routes_ui import router as ui_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.middleware import RequestIDMiddleware
from app.services.event_logger import EventLoggerService
from app.services.llm_client import LLMClientService
from app.services.metrics import MetricsService
from app.services.orchestrator_service import OrchestratorService
from app.services.recommendation_service import RecommendationService
from app.services.storage_blob import BlobStorageService


def _build_lifespan(runtime_settings: Settings):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger = logging.getLogger("app.startup")

        if runtime_settings.auth_enabled and not runtime_settings.api_key:
            logger.warning("auth_enabled_without_api_key")

        if not hasattr(app.state, "metrics"):
            app.state.metrics = MetricsService()

        if not hasattr(app.state, "event_logger"):
            storage = BlobStorageService(runtime_settings)
            app.state.storage = storage
            app.state.event_logger = EventLoggerService(
                storage_service=storage,
                metrics_service=app.state.metrics,
                settings=runtime_settings,
            )
        if not hasattr(app.state, "llm_client"):
            app.state.llm_client = LLMClientService(runtime_settings)
        if not hasattr(app.state, "recommendation_service"):
            app.state.recommendation_service = RecommendationService(runtime_settings)
        if not hasattr(app.state, "orchestrator_service"):
            app.state.orchestrator_service = OrchestratorService(
                llm_client=app.state.llm_client,
                recommendation_service=app.state.recommendation_service,
                event_logger=app.state.event_logger,
                metrics=app.state.metrics,
            )

        logger.info("startup_complete", extra={"auth_enabled": runtime_settings.auth_enabled})
        yield

        storage = getattr(app.state, "storage", None)
        if storage:
            await storage.close()

    return lifespan


def create_app(settings: Settings | None = None) -> FastAPI:
    runtime_settings = settings or get_settings()
    configure_logging(runtime_settings.log_level)

    app = FastAPI(
        title="FittingSpace Logging PoC",
        version="0.1.0",
        lifespan=_build_lifespan(runtime_settings),
    )

    app.state.settings = runtime_settings

    app.add_middleware(RequestIDMiddleware)
    app.include_router(ui_router)
    app.include_router(chat_router)
    app.include_router(orchestrate_router)
    app.include_router(style_router)
    app.include_router(recommend_router)
    app.include_router(events_router)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    settings = get_settings()
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port)
