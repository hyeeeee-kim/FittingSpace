from __future__ import annotations

from app.schemas.orchestrate import OrchestrateContext, OrchestrateImages
from app.services.intent_router import (
    extract_hints,
    has_recommendation_intent,
    has_style_intent_signal,
    route_intent,
)


def test_has_recommendation_intent_detects_ko_and_en_keywords() -> None:
    assert has_recommendation_intent("봄 출근룩 코디 추천해줘")
    assert has_recommendation_intent("can you recommend a similar outfit?")
    assert not has_recommendation_intent("오늘 기분이 어때?")


def test_has_style_intent_signal_detects_style_phrases() -> None:
    assert has_style_intent_signal("이 착장 어때?")
    assert has_style_intent_signal("스타일 분석 부탁해")
    assert not has_style_intent_signal("하의 추천해줘")


def test_route_intent_chat_style_recommend_hybrid() -> None:
    no_image = OrchestrateImages()
    user_image = OrchestrateImages(user_outfit="https://example.com/user.jpg")

    assert route_intent("안녕", no_image) == "chat"
    assert route_intent("상의 추천해줘", no_image) == "recommend"
    assert route_intent("이 착장 어때?", user_image) == "style"
    assert route_intent("이 착장 어때? 비슷한 코디 추천해줘", user_image) == "hybrid"


def test_extract_hints_context_overrides_inferred_values() -> None:
    context = OrchestrateContext(gender="female", season="여름", occasion="date", category="bottom")
    hints = extract_hints("봄 남성 출근룩 상의 추천", context, explicit_mode=None)

    assert hints.gender == "female"
    assert hints.season == "여름"
    assert hints.occasion == "date"
    assert hints.category == "bottom"


def test_extract_hints_infers_obvious_values() -> None:
    hints = extract_hints("봄 남성 출근룩 추천", OrchestrateContext(), explicit_mode=None)
    assert hints.gender == "male"
    assert hints.season == "봄"
    assert hints.occasion == "office"
    assert hints.mode == "outfit"


def test_mode_inference_order_is_locked() -> None:
    explicit_wins = extract_hints(
        "원피스 코디 추천",
        OrchestrateContext(category="overall"),
        explicit_mode="outfit",
    )
    assert explicit_wins.mode == "outfit"

    overall_wins = extract_hints("원피스 코디 추천", OrchestrateContext(), explicit_mode=None)
    assert overall_wins.category == "overall"
    assert overall_wins.mode == "overall"

    full_look = extract_hints("미니멀 룩 추천", OrchestrateContext(), explicit_mode=None)
    assert full_look.mode == "outfit"

    default_single = extract_hints("네이비 셔츠 알려줘", OrchestrateContext(), explicit_mode=None)
    assert default_single.mode == "single"
