from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.event_logger import EventLoggerService
from app.services.metrics import MetricsService


class FakeStorage:
    async def upload_event(self, event):
        return f"poc/blob/{event.event_id}.json"


def build_test_app():
    settings = Settings(
        AUTH_ENABLED=False,
        AZURE_STORAGE_CONNECTION_STRING="UseDevelopmentStorage=true",
        API_KEY="test-key",
    )
    app = create_app(settings=settings)
    metrics = MetricsService()
    app.state.metrics = metrics
    app.state.event_logger = EventLoggerService(
        storage_service=FakeStorage(),
        metrics_service=metrics,
        settings=settings,
    )
    return app


def test_ui_route_returns_html() -> None:
    app = build_test_app()

    with TestClient(app) as client:
        response = client.get("/ui")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "FittingSpace Logging PoC Console" in response.text


def test_root_route_returns_html() -> None:
    app = build_test_app()

    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "Send /chat" in response.text
