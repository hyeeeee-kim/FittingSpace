from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.event_logger import EventLoggerService
from app.services.llm_client import LLMClientService, LLMGenerationResult
from app.services.metrics import MetricsService
from app.services.storage_blob import StorageUploadError


class FakeStorage:
    def __init__(self) -> None:
        self.events = []

    async def upload_event(self, event):
        self.events.append(event)
        return f"poc/blob/{event.event_id}.json"


class FailingStorage:
    async def upload_event(self, event):
        raise StorageUploadError("simulated upload failure")


def build_test_app(storage, auth_enabled: bool = False, **settings_overrides) -> tuple:
    base_settings = {
        "AUTH_ENABLED": auth_enabled,
        "AZURE_STORAGE_CONNECTION_STRING": "UseDevelopmentStorage=true",
        "API_KEY": "test-key",
        "MODEL_PROVIDER": "mock",
        "FALLBACK_TO_MOCK": True,
    }
    base_settings.update(settings_overrides)

    settings = Settings(**base_settings)
    app = create_app(settings=settings)
    metrics = MetricsService()
    event_logger = EventLoggerService(
        storage_service=storage,
        metrics_service=metrics,
        settings=settings,
    )
    app.state.metrics = metrics
    app.state.event_logger = event_logger
    return app, storage


def _event_payload(storage: FakeStorage, event_name: str) -> dict:
    for event in storage.events:
        if event.event_name == event_name:
            return event.payload
    raise AssertionError(f"event not found: {event_name}")


def _to_mojibake(s: str) -> str:
    return s.encode("utf-8").decode("latin-1")


def test_chat_emits_events_and_metrics() -> None:
    app, storage = build_test_app(FakeStorage())

    with TestClient(app) as client:
        payload = {"message": "\uc548\ub155\ud558\uc138\uc694 fitting"}
        response = client.post("/chat", json=payload)

        assert response.status_code == 200
        content_type = response.headers["content-type"].lower()
        assert "application/json" in content_type
        assert "charset=utf-8" in content_type
        body = response.json()
        assert body["trace_id"]
        assert body["request_id"]
        assert body["session_id"]
        assert body["latency_ms"] >= 300

        assert len(storage.events) == 5
        trace_ids = {str(evt.trace_id) for evt in storage.events}
        assert len(trace_ids) == 1

        started_payload = _event_payload(storage, "fs.ai.generation_started")
        assert started_payload["provider"] == "mock"
        assert started_payload["model_or_deployment"] == "mock-v1"

        succeeded_payload = _event_payload(storage, "fs.ai.generation_succeeded")
        assert succeeded_payload["provider"] == "mock"
        assert succeeded_payload["model_or_deployment"] == "mock-v1"
        assert succeeded_payload["tokens_in"] >= 1
        assert succeeded_payload["tokens_out"] >= 1

        serialized = [json.dumps(evt.model_dump(mode="json"), ensure_ascii=False) for evt in storage.events]
        assert all(payload["message"] not in line for line in serialized)

        metrics = client.get("/metrics/basic")
        assert metrics.status_code == 200
        metrics_body = metrics.json()
        assert metrics_body["total_events"] == 5
        assert metrics_body["by_domain"]["fs.chat"] == 3
        assert metrics_body["by_domain"]["fs.ai"] == 2
        assert metrics_body["total_chat_requests"] == 1
        assert metrics_body["last_chat_trace_id"] == body["trace_id"]


def test_chat_azure_provider_with_mocked_client(monkeypatch) -> None:
    app, storage = build_test_app(
        FakeStorage(),
        MODEL_PROVIDER="azure_openai",
        FALLBACK_TO_MOCK=False,
        AZURE_OPENAI_ENDPOINT="https://example.openai.azure.com/",
        AZURE_OPENAI_API_KEY="test-api-key",
        AZURE_OPENAI_API_VERSION="2025-01-01-preview",
        AZURE_OPENAI_DEPLOYMENT="gpt-4o-mini",
    )

    class FakeUsage:
        prompt_tokens = 13
        completion_tokens = 9

    class FakeMessage:
        content = "Azure mocked reply"

    class FakeChoice:
        message = FakeMessage()

    class FakeCompletion:
        choices = [FakeChoice()]
        usage = FakeUsage()

    class FakeCompletions:
        def create(self, **kwargs):
            assert kwargs["model"] == "gpt-4o-mini"
            return FakeCompletion()

    class FakeChat:
        def __init__(self) -> None:
            self.completions = FakeCompletions()

    class FakeAzureClient:
        def __init__(self) -> None:
            self.chat = FakeChat()

    monkeypatch.setattr(LLMClientService, "_build_azure_client", lambda self: FakeAzureClient())

    with TestClient(app) as client:
        response = client.post("/chat", json={"message": "hello azure"})
        assert response.status_code == 200
        assert response.json()["reply"] == "Azure mocked reply"

    assert len(storage.events) == 5
    started_payload = _event_payload(storage, "fs.ai.generation_started")
    assert started_payload["provider"] == "azure_openai"
    assert started_payload["model_or_deployment"] == "gpt-4o-mini"

    succeeded_payload = _event_payload(storage, "fs.ai.generation_succeeded")
    assert succeeded_payload["provider"] == "azure_openai"
    assert succeeded_payload["model_or_deployment"] == "gpt-4o-mini"
    assert succeeded_payload["tokens_in"] == 13
    assert succeeded_payload["tokens_out"] == 9

    serialized = [json.dumps(evt.model_dump(mode="json"), ensure_ascii=False) for evt in storage.events]
    assert all("hello azure" not in line for line in serialized)


def test_chat_azure_fixes_mojibake_reply(monkeypatch) -> None:
    app, _ = build_test_app(
        FakeStorage(),
        MODEL_PROVIDER="azure_openai",
        FALLBACK_TO_MOCK=False,
        AZURE_OPENAI_ENDPOINT="https://example.openai.azure.com/",
        AZURE_OPENAI_API_KEY="test-api-key",
        AZURE_OPENAI_API_VERSION="2025-01-01-preview",
        AZURE_OPENAI_DEPLOYMENT="gpt-4o-mini",
    )

    expected = "\uce90\uc8fc\uc5bc\ud55c \ud1a4\uc758 \uc2a4\ud0c0\uc77c \uc81c\uc548\uc785\ub2c8\ub2e4."

    class FakeUsage:
        prompt_tokens = 14
        completion_tokens = 10

    class FakeMessage:
        content = _to_mojibake(expected)

    class FakeChoice:
        message = FakeMessage()

    class FakeCompletion:
        choices = [FakeChoice()]
        usage = FakeUsage()

    class FakeCompletions:
        def create(self, **kwargs):
            return FakeCompletion()

    class FakeChat:
        def __init__(self) -> None:
            self.completions = FakeCompletions()

    class FakeAzureClient:
        def __init__(self) -> None:
            self.chat = FakeChat()

    monkeypatch.setattr(LLMClientService, "_build_azure_client", lambda self: FakeAzureClient())

    with TestClient(app) as client:
        response = client.post("/chat", json={"message": "korean reply please"})

    assert response.status_code == 200
    assert response.json()["reply"] == expected
    assert expected in response.text
    assert _to_mojibake(expected) not in response.text


def test_chat_route_normalizes_mojibake_before_return(monkeypatch) -> None:
    app, _ = build_test_app(FakeStorage(), MODEL_PROVIDER="mock")
    expected = "\uce90\uc8fc\uc5bc\ud55c \ud1a4\uc758 \uc2a4\ud0c0\uc77c \uc81c\uc548\uc785\ub2c8\ub2e4."

    async def fake_generate_reply(self, *, message, language):
        return LLMGenerationResult(
            reply=_to_mojibake(expected),
            provider="mock",
            model_or_deployment="mock-v1",
            latency_ms=1,
            tokens_in=1,
            tokens_out=1,
        )

    monkeypatch.setattr(LLMClientService, "generate_reply", fake_generate_reply)

    with TestClient(app) as client:
        response = client.post("/chat", json={"message": "korean reply please"})

    assert response.status_code == 200
    assert response.json()["reply"] == expected


def test_chat_returns_503_on_storage_failure() -> None:
    app, _ = build_test_app(FailingStorage())

    with TestClient(app) as client:
        response = client.post("/chat", json={"message": "hello"})

        assert response.status_code == 503
        assert "Event storage unavailable" in response.json()["detail"]


def test_chat_returns_502_when_azure_fails_without_fallback(monkeypatch) -> None:
    app, _ = build_test_app(
        FakeStorage(),
        MODEL_PROVIDER="azure_openai",
        FALLBACK_TO_MOCK=False,
        AZURE_OPENAI_ENDPOINT="https://example.openai.azure.com/",
        AZURE_OPENAI_API_KEY="test-api-key",
        AZURE_OPENAI_DEPLOYMENT="gpt-4o-mini",
    )

    class FailingCompletions:
        def create(self, **kwargs):
            raise RuntimeError("simulated azure error")

    class FailingChat:
        def __init__(self) -> None:
            self.completions = FailingCompletions()

    class FailingAzureClient:
        def __init__(self) -> None:
            self.chat = FailingChat()

    monkeypatch.setattr(LLMClientService, "_build_azure_client", lambda self: FailingAzureClient())

    with TestClient(app) as client:
        response = client.post("/chat", json={"message": "hello"})
        assert response.status_code == 502
        assert "LLM generation failed" in response.json()["detail"]


def test_chat_requires_api_key_when_auth_enabled() -> None:
    app, _ = build_test_app(FakeStorage(), auth_enabled=True)

    with TestClient(app) as client:
        unauthorized = client.post("/chat", json={"message": "hello"})
        assert unauthorized.status_code == 401

        authorized = client.post(
            "/chat",
            json={"message": "hello"},
            headers={"X-API-Key": "test-key"},
        )
        assert authorized.status_code == 200


def test_events_batch_accepts_and_rejects_individually() -> None:
    app, storage = build_test_app(FakeStorage())

    valid_event = {
        "event_id": str(uuid4()),
        "event_name": "fs.dx.manual_injected",
        "event_version": 1,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "received_at": datetime.now(timezone.utc).isoformat(),
        "trace_id": str(uuid4()),
        "request_id": "req-batch-1",
        "payload": {"source": "test"},
    }

    invalid_event = {
        "event_id": str(uuid4()),
        "event_name": "invalid.event",
        "event_version": 1,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "received_at": datetime.now(timezone.utc).isoformat(),
        "trace_id": str(uuid4()),
        "request_id": "req-batch-2",
        "payload": {"source": "test"},
    }

    with TestClient(app) as client:
        response = client.post("/events", json={"events": [valid_event, invalid_event]})
        assert response.status_code == 200
        body = response.json()
        assert body["accepted"] == 1
        assert body["rejected"] == 1
        assert len(body["errors"]) == 1
        assert len(storage.events) == 1

