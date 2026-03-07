from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.recommend import (
    RecommendCoordinateSet,
    RecommendOutfitDebug,
    RecommendProductResult,
    RecommendScoreBreakdown,
)


def _build_app() -> TestClient:
    settings = Settings(
        AUTH_ENABLED=False,
        AZURE_STORAGE_CONNECTION_STRING="UseDevelopmentStorage=true",
        API_KEY="test-key",
    )
    app = create_app(settings=settings)
    return TestClient(app)


def _product(product_id: str, category: str) -> RecommendProductResult:
    return RecommendProductResult(
        rank=1,
        product_id=product_id,
        name=product_id,
        category_code=category,
        category_label=category,
        score=0.88,
        style_tags=["\ubbf8\ub2c8\uba40", "\uc624\ud53c\uc2a4"],
        occasion=["office", "daily"],
        thumbnail_url="https://example.com/a.jpg",
        images=[],
    )


def test_recommend_outfit_response_schema_with_coordinate_sets() -> None:
    with _build_app() as client:
        service = client.app.state.recommendation_service

        def fake_recommend_outfit(_body):
            breakdown = RecommendScoreBreakdown(
                query_relevance=0.31,
                occasion=0.12,
                season=0.10,
                style_coherence=0.11,
                formality=0.08,
                fit_compatibility=0.07,
                color_compatibility=0.08,
                diversity_penalty=-0.02,
            )
            coordinate_set = RecommendCoordinateSet(
                rank=1,
                score=0.85,
                score_breakdown=breakdown,
                type="separate",
                upper=_product("upper_001", "upper"),
                bottom=_product("bottom_001", "bottom"),
                reason_tags=["office_match", "spring_match", "neutral_color_pairing"],
            )
            return {
                "coordinate_sets": [coordinate_set],
                "debug": RecommendOutfitDebug(
                    upper_candidate_count=5,
                    bottom_candidate_count=4,
                    overall_candidate_count=2,
                    combination_count=20,
                ),
                "upper_results": [_product("upper_001", "upper")],
                "bottom_results": [_product("bottom_001", "bottom")],
            }

        service.recommend_outfit = fake_recommend_outfit

        response = client.post(
            "/recommend",
            json={
                "query": "spring office outfit recommendation",
                "mode": "outfit",
                "top_k": 3,
                "filters": {"gender": "male", "season": "\ubd04", "occasion": "office"},
            },
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "outfit"
    assert payload["top_k"] == 3
    assert "coordinate_sets" in payload
    assert "debug" in payload
    assert payload["coordinate_sets"][0]["type"] == "separate"
    assert "score_breakdown" in payload["coordinate_sets"][0]
    assert payload["coordinate_sets"][0]["score_breakdown"]["query_relevance"] == 0.31
    assert payload["debug"]["combination_count"] == 20


def test_recommend_returns_400_for_invalid_filter_enum() -> None:
    with _build_app() as client:
        response = client.post(
            "/recommend",
            json={
                "query": "invalid filter test",
                "mode": "single",
                "top_k": 3,
                "filters": {"season": "invalid-season"},
            },
        )

    assert response.status_code == 400
    assert "invalid filters.season" in response.json()["detail"]


def test_recommend_returns_400_for_invalid_mode() -> None:
    with _build_app() as client:
        response = client.post(
            "/recommend",
            json={
                "query": "mode test",
                "mode": "invalid-mode",
                "top_k": 3,
            },
        )

    assert response.status_code == 400
    assert "invalid mode" in response.json()["detail"]
