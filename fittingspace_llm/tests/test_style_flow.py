from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.style import StyleEvaluationPayload, StyleRecommendation
from app.services.event_logger import EventLoggerService
from app.services.llm_client import LLMClientService, StyleGenerationResult
from app.services.metrics import MetricsService
from app.services.storage_blob import StorageUploadError


class FakeStorage:
    def __init__(self) -> None:
        self.events = []

    async def upload_event(self, event: Any) -> str:
        self.events.append(event)
        return f"poc/blob/{event.event_id}.json"


def build_test_app(storage: FakeStorage, **settings_overrides) -> tuple:
    base_settings = {
        "AUTH_ENABLED": False,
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


def test_style_mock_mode_returns_schema_and_events() -> None:
    app, storage = build_test_app(FakeStorage())
    user_url = "https://example.com/outfit.jpg?sig=abc123"

    body = {
        "message": "office style check",
        "images": {"user_outfit": user_url},
        "context": {"occasion": "office", "season": "fall", "gender": "unisex"},
    }

    with TestClient(app) as client:
        response = client.post("/chat/style", json=body)

    assert response.status_code == 200
    content_type = response.headers["content-type"].lower()
    assert "application/json" in content_type
    assert "charset=utf-8" in content_type
    payload = response.json()
    assert payload["trace_id"]
    assert payload["request_id"]
    assert payload["session_id"]
    assert isinstance(payload["style_score"], float)
    assert 0.0 <= payload["style_score"] <= 10.0
    assert isinstance(payload["one_line"], str) and payload["one_line"]
    assert isinstance(payload["reasons"], list) and payload["reasons"]
    assert isinstance(payload["tips"], list) and payload["tips"]
    assert isinstance(payload["recommendations"], list) and payload["recommendations"]
    assert payload["latency_ms"] >= 0

    assert len(storage.events) == 6
    trace_ids = {str(evt.trace_id) for evt in storage.events}
    assert len(trace_ids) == 1

    started_payload = _event_payload(storage, "fs.ai.generation_started")
    assert started_payload["provider"] == "mock"
    assert started_payload["model_or_deployment"] == "mock-v1"
    assert started_payload["has_images"] is True
    assert started_payload["image_count"] == 1

    style_payload = _event_payload(storage, "fs.fit.style_scored")
    assert isinstance(style_payload["style_score"], float)
    assert style_payload["image_types_present"] == ["user_outfit"]

    assistant_payload = _event_payload(storage, "fs.chat.assistant_message_received")
    assert assistant_payload["reply_length"] > 0

    serialized = [json.dumps(evt.model_dump(mode="json"), ensure_ascii=False) for evt in storage.events]
    assert all(body["message"] not in line for line in serialized)
    assert all(user_url not in line for line in serialized)


def test_style_requires_user_outfit_image() -> None:
    app, _ = build_test_app(FakeStorage())

    with TestClient(app) as client:
        response = client.post(
            "/chat/style",
            json={
                "message": "missing image",
                "images": {"product": "https://example.com/product.jpg?sig=123"},
            },
        )

    assert response.status_code == 422


def test_style_azure_mode_fixes_mojibake_output(monkeypatch) -> None:
    app, storage = build_test_app(
        FakeStorage(),
        MODEL_PROVIDER="azure_openai",
        FALLBACK_TO_MOCK=False,
        AZURE_OPENAI_ENDPOINT="https://example.openai.azure.com/",
        AZURE_OPENAI_API_KEY="test-api-key",
        AZURE_OPENAI_API_VERSION="2025-01-01-preview",
        AZURE_OPENAI_DEPLOYMENT="gpt-4o-mini",
    )

    expected_one_line = "\uc804\uccb4 \uc0c9 \uc870\ud569\uc774 \uc870\ud654\ub86d\uace0 \uc2e4\ub8e8\uc5e3 \uade0\ud615\uc774 \uc88b\uc2b5\ub2c8\ub2e4."
    expected_reasons = [
        "\uc0c1\uc758\uc640 \ud558\uc758\uc758 \uba85\ub3c4 \ub300\ube44\uac00 \uc548\uc815\uc801\uc785\ub2c8\ub2e4.",
        "\uc544\uc6b0\ud130 \ub808\uc774\uc5b4\ub9c1\uc774 \uccb4\ud615 \ubcf4\uc815\uc5d0 \ub3c4\uc6c0\uc774 \ub429\ub2c8\ub2e4.",
    ]
    expected_tips = [
        "\uc2e0\ubc1c \ud1a4\uc744 \ubc14\uc9c0\uc640 \ub9de\ucd94\uba74 \ub2e4\ub9ac\uac00 \uae38\uc5b4 \ubcf4\uc785\ub2c8\ub2e4.",
        "\uc561\uc138\uc11c\ub9ac\ub294 \ud55c \ud3ec\uc778\ud2b8\ub9cc \uac15\uc870\ud574 \ubc00\ub3c4\ub97c \uc870\uc808\ud558\uc138\uc694.",
    ]
    expected_recommendations = [
        {"item": "\ub85c\ud37c", "why": "\ud604\uc7ac \ub8e9\uc758 \ud3ec\uba40 \ubc38\ub7f0\uc2a4\ub97c \uc720\uc9c0\ud558\uae30 \uc27d\uc2b5\ub2c8\ub2e4."},
        {"item": "\uc2ec\ud50c \ud1a0\ud2b8\ubc31", "why": "\uc2e4\ub8e8\uc5e3 \ud750\ub984\uc744 \ub04a\uc9c0 \uc54a\uace0 \uc644\uc131\ub3c4\ub97c \ub192\uc785\ub2c8\ub2e4."},
    ]

    style_json = json.dumps(
        {
            "style_score": 8.6,
            "one_line": _to_mojibake(expected_one_line),
            "reasons": [_to_mojibake(item) for item in expected_reasons],
            "tips": [_to_mojibake(item) for item in expected_tips],
            "recommendations": [
                {"item": _to_mojibake(rec["item"]), "why": _to_mojibake(rec["why"])}
                for rec in expected_recommendations
            ],
            "confidence": 0.84,
        },
        ensure_ascii=False,
    )

    class FakeUsage:
        prompt_tokens = 190
        completion_tokens = 120

    class FakeMessage:
        content = style_json

    class FakeChoice:
        message = FakeMessage()

    class FakeCompletion:
        choices = [FakeChoice()]
        usage = FakeUsage()

    class FakeCompletions:
        def create(self, **kwargs):
            assert kwargs["model"] == "gpt-4o-mini"
            assert kwargs["temperature"] == 0.2
            return FakeCompletion()

    class FakeChat:
        def __init__(self) -> None:
            self.completions = FakeCompletions()

    class FakeAzureClient:
        def __init__(self) -> None:
            self.chat = FakeChat()

    monkeypatch.setattr(LLMClientService, "_build_azure_client", lambda self: FakeAzureClient())

    body = {
        "message": "check style please",
        "images": {
            "user_outfit": "https://example.com/outfit.jpg?sig=abc123",
            "product": "https://example.com/product.jpg?sig=abc123",
        },
    }

    with TestClient(app) as client:
        response = client.post("/chat/style", json=body)

    assert response.status_code == 200
    payload = response.json()
    assert payload["style_score"] == 8.6
    assert payload["one_line"] == expected_one_line
    assert payload["reasons"] == expected_reasons
    assert payload["tips"] == expected_tips
    assert payload["recommendations"] == expected_recommendations

    started_payload = _event_payload(storage, "fs.ai.generation_started")
    assert started_payload["provider"] == "azure_openai"
    assert started_payload["image_count"] == 2

    scored_payload = _event_payload(storage, "fs.fit.style_scored")
    assert scored_payload["style_score"] == 8.6
    assert scored_payload["image_types_present"] == ["user_outfit", "product"]
    assert scored_payload["confidence"] == 0.84


def test_style_returns_503_on_storage_failure() -> None:
    class FailingStorage:
        async def upload_event(self, event):
            raise StorageUploadError("simulated upload failure")

    app, _ = build_test_app(FailingStorage())
    body = {
        "message": "style request",
        "images": {"user_outfit": "https://example.com/outfit.jpg?sig=abc123"},
    }

    with TestClient(app) as client:
        response = client.post("/chat/style", json=body)

    assert response.status_code == 503
    assert "Event storage unavailable" in response.json()["detail"]


def test_style_route_normalizes_mojibake_before_return(monkeypatch) -> None:
    app, _ = build_test_app(FakeStorage(), MODEL_PROVIDER="mock")

    expected_one_line = "\uc804\uccb4 \uade0\ud615\uc774 \uc88b\uc2b5\ub2c8\ub2e4."
    expected_reason = "\uc0c9\uc870 \ubc38\ub7f0\uc2a4\uac00 \uc548\uc815\uc801\uc785\ub2c8\ub2e4."
    expected_tip = "\ubcfc\ub968 \ud3ec\uc778\ud2b8\ub97c \ud55c \uacf3\ub9cc \uac15\uc870\ud558\uc138\uc694."
    expected_item = "\uc2ac\ub9bc \ubca8\ud2b8"
    expected_why = "\uc2e4\ub8e8\uc5e3 \ube44\uc728\uc744 \uc815\ub9ac\ud574 \uc900\uc218\ud55c \uc778\uc0c1\uc744 \ub9cc\ub4ed\ub2c8\ub2e4."

    async def fake_generate_style_evaluation(self, **kwargs):
        payload = StyleEvaluationPayload(
            style_score=8.0,
            one_line=_to_mojibake(expected_one_line),
            reasons=[_to_mojibake(expected_reason)],
            tips=[_to_mojibake(expected_tip)],
            recommendations=[
                StyleRecommendation(
                    item=_to_mojibake(expected_item),
                    why=_to_mojibake(expected_why),
                )
            ],
            confidence=None,
        )
        return StyleGenerationResult(
            payload=payload,
            provider="mock",
            model_or_deployment="mock-v1",
            latency_ms=1,
            tokens_in=1,
            tokens_out=1,
            reply_length=10,
        )

    monkeypatch.setattr(
        LLMClientService,
        "generate_style_evaluation",
        fake_generate_style_evaluation,
    )

    body = {
        "message": "style check",
        "images": {"user_outfit": "https://example.com/outfit.jpg?sig=abc123"},
    }

    with TestClient(app) as client:
        response = client.post("/chat/style", json=body)

    assert response.status_code == 200
    payload = response.json()
    assert payload["one_line"] == expected_one_line
    assert payload["reasons"] == [expected_reason]
    assert payload["tips"] == [expected_tip]
    assert payload["recommendations"] == [{"item": expected_item, "why": expected_why}]
