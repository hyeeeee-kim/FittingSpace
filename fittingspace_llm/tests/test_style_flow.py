from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.style import StyleEvaluationPayload, StyleMinimalChange, StyleTpoGroups, TpoLabelReason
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
        "context": {"occasion": "office", "season": "\uac00\uc744", "gender": "unisex", "category": "upper"},
    }

    with TestClient(app) as client:
        response = client.post("/chat/style", json=body)

    assert response.status_code == 200
    payload = response.json()
    assert payload["trace_id"]
    assert payload["request_id"]
    assert payload["session_id"]
    assert isinstance(payload["style_score"], float)
    assert isinstance(payload["one_line"], str) and payload["one_line"]
    assert isinstance(payload["strengths"], list) and payload["strengths"]
    assert isinstance(payload["cautions"], list)
    assert payload["tpo"]["primary"]
    assert payload["minimal_change"]["action"] in {"replace_upper", "replace_bottom", "replace_with_overall"}
    assert payload["latency_ms"] >= 0

    assert len(storage.events) == 6
    started_payload = _event_payload(storage, "fs.ai.generation_started")
    assert started_payload["provider"] == "mock"
    assert started_payload["has_images"] is True
    assert started_payload["image_count"] == 1

    style_payload = _event_payload(storage, "fs.fit.style_scored")
    assert isinstance(style_payload["style_score"], float)
    assert style_payload["image_types_present"] == ["user_outfit"]
    assert style_payload["minimal_change_action"] == payload["minimal_change"]["action"]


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

    expected_one_line = "\uc804\uccb4 \uc2e4\ub8e8\uc5e3\uc774 \ub2e8\uc815\ud558\uace0 \uc624\ud53c\uc2a4 TPO\uc5d0 \uac00\uc7a5 \ubb34\ub09c\ud569\ub2c8\ub2e4."
    expected_strength = "\uc0c9 \ubc38\ub7f0\uc2a4\uac00 \uc548\uc815\uc801\uc785\ub2c8\ub2e4."
    expected_caution = "\ud3ec\ub9d0\ud55c \uc778\uc0c1\uc744 \ub354 \uc8fc\ub824\uba74 \uad6c\uc870\uac10\uc774 \ud544\uc694\ud569\ub2c8\ub2e4."
    expected_primary_reason = "\uc154\uce20\uc640 \ud32c\uce20 \ube44\uc728\uc774 \ub2e8\uc815\ud569\ub2c8\ub2e4."
    expected_change_reason = "\uc0c1\uc758\uc5d0 \uad6c\uc870\uac10\uc744 \ub354\ud558\uba74 \ud3ec\ub9d0 \ubc38\ub7f0\uc2a4\uac00 \ubcf4\uac15\ub429\ub2c8\ub2e4."

    style_json = json.dumps(
        {
            "style_score": 8.6,
            "one_line": _to_mojibake(expected_one_line),
            "strengths": [_to_mojibake(expected_strength)],
            "cautions": [_to_mojibake(expected_caution)],
            "tpo": {
                "primary": [{"label": "office", "reason": _to_mojibake(expected_primary_reason)}],
                "secondary": [{"label": "date", "reason": _to_mojibake("\uae54\ub054\ud55c \uc778\uc0c1\uc73c\ub85c \ubb34\ub09c\ud569\ub2c8\ub2e4.")}],
                "avoid": [{"label": "festival", "reason": _to_mojibake("\ud3ec\uc778\ud2b8 \uc694\uc18c\uac00 \ubd80\uc871\ud569\ub2c8\ub2e4.")}],
            },
            "minimal_change": {
                "action": "replace_upper",
                "reason": _to_mojibake(expected_change_reason),
                "expected_effect": _to_mojibake("formal_balance"),
            },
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
    assert payload["strengths"] == [expected_strength]
    assert payload["cautions"] == [expected_caution]
    assert payload["tpo"]["primary"] == [{"label": "office", "reason": expected_primary_reason}]
    assert payload["minimal_change"]["reason"] == expected_change_reason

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
    expected_strength = "\uc0c9\uc870 \ubc38\ub7f0\uc2a4\uac00 \uc548\uc815\uc801\uc785\ub2c8\ub2e4."
    expected_caution = "\ud3ec\uc778\ud2b8\ub294 \ud55c \uacf3\ub9cc \uac15\uc870\ud558\uc138\uc694."
    expected_primary_reason = "\ub2e8\uc815\ud55c \ube44\uc728\uc774 \uc624\ud53c\uc2a4\uc5d0 \uc798 \ub9de\uc2b5\ub2c8\ub2e4."
    expected_change_reason = "\uc544\uc6b0\ud130\ub97c \ub354\ud558\uba74 \uc778\uc0c1\uc774 \ub354 \uc815\ub9ac\ub429\ub2c8\ub2e4."

    async def fake_generate_style_evaluation(self, **kwargs):
        payload = StyleEvaluationPayload(
            style_score=8.0,
            one_line=_to_mojibake(expected_one_line),
            strengths=[_to_mojibake(expected_strength)],
            cautions=[_to_mojibake(expected_caution)],
            tpo=StyleTpoGroups(
                primary=[TpoLabelReason(label="office", reason=_to_mojibake(expected_primary_reason))],
                secondary=[],
                avoid=[],
            ),
            minimal_change=StyleMinimalChange(
                action="replace_upper",
                reason=_to_mojibake(expected_change_reason),
                expected_effect=_to_mojibake("formal_balance"),
            ),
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
    assert payload["strengths"] == [expected_strength]
    assert payload["cautions"] == [expected_caution]
    assert payload["tpo"]["primary"] == [{"label": "office", "reason": expected_primary_reason}]
    assert payload["minimal_change"]["reason"] == expected_change_reason
