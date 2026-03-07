from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.schemas.orchestrate import OrchestrateContext, OrchestrateImages

IntentType = Literal["chat", "style", "recommend", "hybrid"]
RecommendMode = Literal["single", "overall", "outfit"]

_RECOMMEND_KEYWORDS = (
    "추천",
    "코디",
    "어울리는",
    "매치",
    "상의",
    "하의",
    "아우터",
    "원피스",
    "바지",
    "치마",
    "룩",
    "스타일 추천",
    "similar",
    "recommend",
    "outfit",
    "coordinate",
)
_STYLE_SIGNAL_KEYWORDS = (
    "어때",
    "평가",
    "분석",
    "스타일 분석",
    "핏",
    "괜찮아",
    "잘 어울려",
    "출근룩으로 어떤지",
)
_FULL_LOOK_KEYWORDS = ("코디", "룩", "outfit", "coordinate", "매치")

_GENDER_KEYWORDS: dict[str, tuple[str, ...]] = {
    "male": ("남성", "남자", "men", "mens", "male"),
    "female": ("여성", "여자", "women", "womens", "female"),
    "unisex": ("공용", "유니섹스", "남녀공용", "unisex"),
}
_SEASON_KEYWORDS: dict[str, tuple[str, ...]] = {
    "봄": ("봄", "spring"),
    "여름": ("여름", "summer"),
    "가을": ("가을", "autumn", "fall"),
    "겨울": ("겨울", "winter"),
    "사계절": ("사계절", "all season", "all-season"),
}
_OCCASION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "office": ("출근", "오피스", "office", "work"),
    "daily": ("데일리", "일상", "daily", "casual"),
    "date": ("데이트", "date"),
    "formal": ("포멀", "정장", "formal"),
    "festival": ("페스티벌", "festival"),
    "vacation": ("휴양", "바캉스", "vacation", "resort"),
}
_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "overall": ("원피스", "점프수트", "올인원", "드레스", "overall"),
    "upper": ("상의", "셔츠", "티셔츠", "탑", "블라우스", "니트", "아우터"),
    "bottom": ("하의", "바지", "팬츠", "치마", "스커트", "쇼츠"),
}

_VALID_RECOMMEND_MODES = {"single", "overall", "outfit"}


@dataclass(frozen=True, slots=True)
class ExtractedHints:
    gender: str | None
    season: str | None
    occasion: str | None
    category: str | None
    mode: RecommendMode

    def filter_keys(self) -> list[str]:
        keys: list[str] = []
        if self.category:
            keys.append("category")
        if self.gender:
            keys.append("gender")
        if self.season:
            keys.append("season")
        if self.occasion:
            keys.append("occasion")
        return keys


def _normalize_message(message: str) -> str:
    return message.lower().strip()


def _contains_any(message: str, keywords: tuple[str, ...]) -> bool:
    normalized = _normalize_message(message)
    return any(keyword.lower() in normalized for keyword in keywords)


def has_recommendation_intent(message: str) -> bool:
    return _contains_any(message, _RECOMMEND_KEYWORDS)


def has_style_intent_signal(message: str) -> bool:
    return _contains_any(message, _STYLE_SIGNAL_KEYWORDS)


def _has_full_look_keyword(message: str) -> bool:
    return _contains_any(message, _FULL_LOOK_KEYWORDS)


def route_intent(message: str, images: OrchestrateImages | None) -> IntentType:
    has_image = bool(images and images.has_any_image())
    has_recommend = has_recommendation_intent(message)

    if has_image and has_recommend:
        return "hybrid"
    if has_image:
        return "style"
    if has_recommend:
        return "recommend"
    return "chat"


def _infer_from_keywords(message: str, mapping: dict[str, tuple[str, ...]]) -> str | None:
    normalized = _normalize_message(message)
    for canonical, keywords in mapping.items():
        if any(keyword.lower() in normalized for keyword in keywords):
            return canonical
    return None


def _normalize_explicit_mode(mode: str | None) -> str | None:
    if not isinstance(mode, str):
        return None
    cleaned = mode.strip().lower()
    if not cleaned:
        return None
    if cleaned in _VALID_RECOMMEND_MODES:
        return cleaned
    return None


def extract_hints(
    message: str,
    context: OrchestrateContext | None,
    explicit_mode: str | None,
) -> ExtractedHints:
    context_obj = context or OrchestrateContext()
    context_clean = context_obj.clean_dict()

    inferred_gender = _infer_from_keywords(message, _GENDER_KEYWORDS)
    inferred_season = _infer_from_keywords(message, _SEASON_KEYWORDS)
    inferred_occasion = _infer_from_keywords(message, _OCCASION_KEYWORDS)
    inferred_category = _infer_from_keywords(message, _CATEGORY_KEYWORDS)

    gender = context_clean.get("gender") or inferred_gender
    season = context_clean.get("season") or inferred_season
    occasion = context_clean.get("occasion") or inferred_occasion
    category = context_clean.get("category") or inferred_category

    normalized_mode = _normalize_explicit_mode(explicit_mode)
    if normalized_mode is not None:
        mode: RecommendMode = normalized_mode  # type: ignore[assignment]
    elif category == "overall":
        mode = "overall"
    elif _has_full_look_keyword(message):
        mode = "outfit"
    else:
        mode = "single"

    return ExtractedHints(
        gender=gender,
        season=season,
        occasion=occasion,
        category=category,
        mode=mode,
    )
