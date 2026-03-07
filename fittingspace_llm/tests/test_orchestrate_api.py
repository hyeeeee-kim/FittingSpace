from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.recommend import RecommendProductResult
from app.schemas.style import StyleEvaluationPayload, StyleRecommendation
from app.services.event_logger import EventLoggerService
from app.services.llm_client import LLMClientService, LLMGenerationResult, StyleGenerationResult
from app.services.metrics import MetricsService


class FakeStorage:
    def __init__(self) -> None:
        self.events = []

    async def upload_event(self, event):
        self.events.append(event)
        return f"poc/blob/{event.event_id}.json"


def build_test_app(storage: FakeStorage) -> tuple:
    settings = Settings(
        AUTH_ENABLED=False,
        AZURE_STORAGE_CONNECTION_STRING="UseDevelopmentStorage=true",
        API_KEY="test-key",
        MODEL_PROVIDER="mock",
        FALLBACK_TO_MOCK=True,
    )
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


def _product(product_id: str, category: str) -> RecommendProductResult:
    return RecommendProductResult(
        rank=1,
        product_id=product_id,
        name=product_id,
        category_code=category,
        category_label=category,
        score=0.88,
        style_tags=["미니멀"],
        occasion=["office"],
        thumbnail_url="https://example.com/thumb.jpg",
        images=[],
    )


def _style_generation_result() -> StyleGenerationResult:
    payload = StyleEvaluationPayload(
        style_score=8.2,
        one_line="전체 비율이 안정적입니다.",
        reasons=["명도 대비가 자연스럽습니다."],
        tips=["신발 톤을 맞추면 더 깔끔합니다."],
        recommendations=[StyleRecommendation(item="로퍼", why="포멀한 균형을 유지하기 쉽습니다.")],
        confidence=0.9,
    )
    return StyleGenerationResult(
        payload=payload,
        provider="mock",
        model_or_deployment="mock-v1",
        latency_ms=12,
        tokens_in=10,
        tokens_out=20,
        reply_length=120,
    )


def test_orchestrate_chat_only_path(monkeypatch) -> None:
    app, storage = build_test_app(FakeStorage())

    async def fake_generate_reply(self, *, message, language):
        return LLMGenerationResult(
            reply="안녕하세요.",
            provider="mock",
            model_or_deployment="mock-v1",
            latency_ms=5,
            tokens_in=1,
            tokens_out=1,
        )

    monkeypatch.setattr(LLMClientService, "generate_reply", fake_generate_reply)

    with TestClient(app) as client:
        response = client.post("/chat/orchestrate", json={"message": "안녕"})

    assert response.status_code == 200
    body = response.json()
    assert body["intent"] == "chat"
    assert "reply" in body["data"]
    assert body["data"]["reply"] == "안녕하세요."
    assert any(evt.event_name == "fs.chat.intent_routed" for evt in storage.events)


def test_orchestrate_style_only_path(monkeypatch) -> None:
    app, _ = build_test_app(FakeStorage())

    async def fake_generate_style_evaluation(self, **kwargs):
        return _style_generation_result()

    monkeypatch.setattr(LLMClientService, "generate_style_evaluation", fake_generate_style_evaluation)

    with TestClient(app) as client:
        response = client.post(
            "/chat/orchestrate",
            json={
                "message": "이 착장 어때?",
                "images": {"user_outfit": "https://example.com/outfit.jpg?sig=abc"},
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["intent"] == "style"
    assert "style_score" in body["data"]
    assert "recommendations" in body["data"]


def test_orchestrate_recommend_only_path() -> None:
    app, _ = build_test_app(FakeStorage())

    with TestClient(app) as client:
        recommendation_service = client.app.state.recommendation_service
        recommendation_service.recommend_single_or_overall = (
            lambda body: {"results": [_product("upper_001", "upper")]}
        )
        response = client.post("/chat/orchestrate", json={"message": "상의 추천해줘"})

    assert response.status_code == 200
    body = response.json()
    assert body["intent"] == "recommend"
    assert body["data"]["mode"] == "single"
    assert len(body["data"]["results"]) == 1


def test_orchestrate_hybrid_happy_path_and_safe_events(monkeypatch) -> None:
    app, storage = build_test_app(FakeStorage())

    async def fake_generate_style_evaluation(self, **kwargs):
        return _style_generation_result()

    monkeypatch.setattr(LLMClientService, "generate_style_evaluation", fake_generate_style_evaluation)

    with TestClient(app) as client:
        recommendation_service = client.app.state.recommendation_service
        recommendation_service.recommend_outfit = lambda body: {
            "coordinate_sets": [],
            "debug": type(
                "Debug",
                (),
                {"model_dump": lambda self, mode="json": {"upper_candidate_count": 0, "bottom_candidate_count": 0, "overall_candidate_count": 0, "combination_count": 0}},
            )(),
            "upper_results": [],
            "bottom_results": [],
        }
        response = client.post(
            "/chat/orchestrate",
            json={
                "message": "이 착장 분석하고 코디 추천해줘",
                "images": {
                    "user_outfit": "https://example.com/outfit.jpg?sig=abc123",
                    "product": "https://example.com/product.jpg?sig=abc123",
                },
                "top_k": 3,
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["intent"] == "hybrid"
    assert set(body["data"].keys()) == {"style", "recommendation", "summary"}
    assert "one_line" in body["data"]["summary"]
    assert "next_action" in body["data"]["summary"]

    event_names = [evt.event_name for evt in storage.events]
    assert "fs.chat.intent_routed" in event_names
    assert "fs.chat.hybrid_started" in event_names
    assert "fs.chat.hybrid_succeeded" in event_names

    allowed_keys = {
        "routed_intent",
        "has_image",
        "image_roles",
        "top_k",
        "mode",
        "extracted_filter_keys",
        "latency_ms",
        "recommendation_hit_count",
        "style_score",
        "error_type",
    }
    for event in storage.events:
        if event.event_name.startswith("fs.chat.intent_routed") or event.event_name.startswith("fs.chat.hybrid_"):
            assert set(event.payload.keys()).issubset(allowed_keys)

    serialized = [json.dumps(evt.model_dump(mode="json"), ensure_ascii=False) for evt in storage.events]
    assert all("이 착장 분석하고 코디 추천해줘" not in row for row in serialized)
    assert all("https://example.com/outfit.jpg?sig=abc123" not in row for row in serialized)
    assert all("https://example.com/product.jpg?sig=abc123" not in row for row in serialized)


def test_orchestrate_style_without_user_outfit_returns_400() -> None:
    app, _ = build_test_app(FakeStorage())

    with TestClient(app) as client:
        response = client.post(
            "/chat/orchestrate",
            json={
                "message": "이 착장 어때?",
                "images": {"product": "https://example.com/product.jpg?sig=abc"},
            },
        )

    assert response.status_code == 400
    assert "requires images.user_outfit" in response.json()["detail"]


def test_orchestrate_hybrid_without_user_outfit_returns_400() -> None:
    app, _ = build_test_app(FakeStorage())

    with TestClient(app) as client:
        response = client.post(
            "/chat/orchestrate",
            json={
                "message": "이 스타일 코디 추천해줘",
                "images": {"product": "https://example.com/product.jpg?sig=abc"},
            },
        )

    assert response.status_code == 400
    assert "requires images.user_outfit" in response.json()["detail"]


def test_orchestrate_invalid_mode_returns_400() -> None:
    app, _ = build_test_app(FakeStorage())

    with TestClient(app) as client:
        response = client.post(
            "/chat/orchestrate",
            json={"message": "추천해줘", "mode": "invalid-mode"},
        )

    assert response.status_code == 400
    assert "invalid mode" in response.json()["detail"]


def test_orchestrate_invalid_top_k_returns_400() -> None:
    app, _ = build_test_app(FakeStorage())

    with TestClient(app) as client:
        response = client.post(
            "/chat/orchestrate",
            json={"message": "추천해줘", "top_k": 0},
        )

    assert response.status_code == 400
    assert "top_k must be greater than 0" in response.json()["detail"]
