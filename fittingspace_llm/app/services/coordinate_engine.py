from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from app.schemas.recommend import RecommendProductResult
from app.services.scoring_rules import (
    COLOR_BLUE_KEYWORDS,
    COLOR_DARK_KEYWORD,
    COLOR_EARTH_KEYWORDS,
    COLOR_LIGHT_KEYWORD,
    COLOR_NEUTRAL_KEYWORDS,
    FIT_COMPATIBILITY,
    FIT_GROUP_ALIASES,
    OCCASION_COMPATIBILITY,
    OCCASION_FORMALITY_TARGET,
    OVERALL_FALLBACK_BONUS,
    QUERY_OCCASION_HINTS,
    QUERY_SEASON_HINTS,
    SCORE_WEIGHTS,
    SEASON_ANY,
    SEASON_COMPATIBILITY,
    SPARSE_CATEGORY_THRESHOLD,
    STYLE_COMPATIBILITY,
    STYLE_FORMALITY,
    STYLE_REASON_TAG,
)

_TOKEN_PATTERN = re.compile(r"[a-z0-9]+|[\uac00-\ud7a3]+")


@dataclass(frozen=True, slots=True)
class CoordinateCandidateItem:
    product: RecommendProductResult
    metadata: dict[str, Any]
    retrieval_score: float


@dataclass(slots=True)
class _ScoredCoordinateCandidate:
    type: Literal["separate", "overall"]
    upper: CoordinateCandidateItem | None
    bottom: CoordinateCandidateItem | None
    overall: CoordinateCandidateItem | None
    base_score: float
    score_breakdown: dict[str, float]
    reason_tags: list[str]
    identity_key: str
    diversity_penalty: float = 0.0
    final_score: float = 0.0


class CoordinateEngine:
    def __init__(
        self,
        *,
        query: str,
        top_k: int,
        requested_occasion: str | None,
        requested_season: str | None,
    ) -> None:
        self._query = query.strip().lower()
        self._query_tokens = _tokenize(self._query)
        self._requested_occasion = requested_occasion or self._detect_occasion()
        self._requested_season = requested_season or self._detect_season()
        self._top_k = top_k
        self._item_token_cache: dict[str, set[str]] = {}
        self._formality_target = OCCASION_FORMALITY_TARGET.get(self._requested_occasion or "", 0.55)

    def build_coordinate_sets(
        self,
        *,
        upper_candidates: list[CoordinateCandidateItem],
        bottom_candidates: list[CoordinateCandidateItem],
        overall_candidates: list[CoordinateCandidateItem],
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        separate_candidates = self._build_separate_candidates(
            upper_candidates=upper_candidates,
            bottom_candidates=bottom_candidates,
        )
        combination_count = len(separate_candidates)

        sparse_categories = (
            len(upper_candidates) < SPARSE_CATEGORY_THRESHOLD
            or len(bottom_candidates) < SPARSE_CATEGORY_THRESHOLD
        )
        overall_scored = self._build_overall_candidates(
            overall_candidates=overall_candidates,
            sparse_categories=sparse_categories,
            has_separate_combinations=combination_count > 0,
        )

        pool = separate_candidates + overall_scored
        ranked = self._rerank_with_diversity(pool=pool, top_k=self._top_k)
        response_sets = self._to_response_sets(ranked)
        debug = {
            "upper_candidate_count": len(upper_candidates),
            "bottom_candidate_count": len(bottom_candidates),
            "overall_candidate_count": len(overall_candidates),
            "combination_count": combination_count,
        }
        return response_sets, debug

    def _build_separate_candidates(
        self,
        *,
        upper_candidates: list[CoordinateCandidateItem],
        bottom_candidates: list[CoordinateCandidateItem],
    ) -> list[_ScoredCoordinateCandidate]:
        candidates: list[_ScoredCoordinateCandidate] = []

        for upper in upper_candidates:
            for bottom in bottom_candidates:
                reason_tags: list[str] = []
                query_raw = self._score_query_relevance_pair(upper=upper, bottom=bottom, reason_tags=reason_tags)
                occasion_raw = self._score_occasion_pair(upper=upper, bottom=bottom, reason_tags=reason_tags)
                season_raw = self._score_season_pair(upper=upper, bottom=bottom, reason_tags=reason_tags)
                style_raw = self._score_style_coherence(upper=upper, bottom=bottom, reason_tags=reason_tags)
                formality_raw = self._score_formality_pair(upper=upper, bottom=bottom, reason_tags=reason_tags)
                fit_raw = self._score_fit_compatibility(upper=upper, bottom=bottom, reason_tags=reason_tags)
                color_raw = self._score_color_compatibility(upper=upper, bottom=bottom, reason_tags=reason_tags)

                weighted = self._build_weighted_breakdown(
                    query_raw=query_raw,
                    occasion_raw=occasion_raw,
                    season_raw=season_raw,
                    style_raw=style_raw,
                    formality_raw=formality_raw,
                    fit_raw=fit_raw,
                    color_raw=color_raw,
                    diversity_penalty=0.0,
                )
                base_score = self._sum_without_diversity(weighted)

                upper_id = upper.product.product_id
                bottom_id = bottom.product.product_id
                candidates.append(
                    _ScoredCoordinateCandidate(
                        type="separate",
                        upper=upper,
                        bottom=bottom,
                        overall=None,
                        base_score=base_score,
                        score_breakdown=weighted,
                        reason_tags=_unique_tags(reason_tags),
                        identity_key=f"separate:{upper_id}:{bottom_id}",
                    )
                )

        return candidates

    def _build_overall_candidates(
        self,
        *,
        overall_candidates: list[CoordinateCandidateItem],
        sparse_categories: bool,
        has_separate_combinations: bool,
    ) -> list[_ScoredCoordinateCandidate]:
        candidates: list[_ScoredCoordinateCandidate] = []

        for overall in overall_candidates:
            reason_tags: list[str] = []
            query_raw = self._score_query_relevance_single(item=overall, reason_tags=reason_tags)
            occasion_raw = self._score_occasion_single(item=overall, reason_tags=reason_tags)
            season_raw = self._score_season_single(item=overall, reason_tags=reason_tags)
            style_raw = self._score_style_single(item=overall, reason_tags=reason_tags)
            formality_raw = self._score_formality_single(item=overall, reason_tags=reason_tags)
            fit_raw = self._score_fit_single(item=overall, reason_tags=reason_tags)
            color_raw = self._score_color_single(item=overall, reason_tags=reason_tags)

            weighted = self._build_weighted_breakdown(
                query_raw=query_raw,
                occasion_raw=occasion_raw,
                season_raw=season_raw,
                style_raw=style_raw,
                formality_raw=formality_raw,
                fit_raw=fit_raw,
                color_raw=color_raw,
                diversity_penalty=0.0,
            )
            base_score = self._sum_without_diversity(weighted)

            if sparse_categories or not has_separate_combinations:
                base_score = _clamp(base_score + OVERALL_FALLBACK_BONUS)
                if "overall_fallback" not in reason_tags:
                    reason_tags.insert(0, "overall_fallback")

            overall_id = overall.product.product_id
            candidates.append(
                _ScoredCoordinateCandidate(
                    type="overall",
                    upper=None,
                    bottom=None,
                    overall=overall,
                    base_score=base_score,
                    score_breakdown=weighted,
                    reason_tags=_unique_tags(reason_tags),
                    identity_key=f"overall:{overall_id}",
                )
            )

        return candidates

    def _rerank_with_diversity(
        self,
        *,
        pool: list[_ScoredCoordinateCandidate],
        top_k: int,
    ) -> list[_ScoredCoordinateCandidate]:
        if not pool:
            return []

        remaining = list(pool)
        selected: list[_ScoredCoordinateCandidate] = []
        target_count = max(0, min(top_k, len(pool)))

        while remaining and len(selected) < target_count:
            scored_remaining: list[tuple[float, float, str, _ScoredCoordinateCandidate, float]] = []
            for candidate in remaining:
                similarity = max(
                    (self._candidate_similarity(candidate, chosen) for chosen in selected),
                    default=0.0,
                )
                diversity_penalty = SCORE_WEIGHTS.diversity_adjustment * similarity
                final_score = _clamp(candidate.base_score - diversity_penalty)
                scored_remaining.append(
                    (
                        final_score,
                        candidate.base_score,
                        candidate.identity_key,
                        candidate,
                        diversity_penalty,
                    )
                )

            scored_remaining.sort(key=lambda item: (-item[0], -item[1], item[2]))
            best_final, _, _, best_candidate, best_penalty = scored_remaining[0]
            best_candidate.diversity_penalty = best_penalty
            best_candidate.final_score = best_final
            best_candidate.score_breakdown["diversity_penalty"] = round(-best_penalty, 4)
            selected.append(best_candidate)
            remaining.remove(best_candidate)

        return selected

    def _to_response_sets(self, ranked: list[_ScoredCoordinateCandidate]) -> list[dict[str, Any]]:
        response: list[dict[str, Any]] = []
        for rank, candidate in enumerate(ranked, start=1):
            response.append(
                {
                    "rank": rank,
                    "score": round(candidate.final_score, 4),
                    "score_breakdown": candidate.score_breakdown,
                    "type": candidate.type,
                    "upper": candidate.upper.product if candidate.upper else None,
                    "bottom": candidate.bottom.product if candidate.bottom else None,
                    "overall": candidate.overall.product if candidate.overall else None,
                    "reason_tags": _limit_reason_tags(candidate.reason_tags),
                }
            )
        return response

    def _build_weighted_breakdown(
        self,
        *,
        query_raw: float,
        occasion_raw: float,
        season_raw: float,
        style_raw: float,
        formality_raw: float,
        fit_raw: float,
        color_raw: float,
        diversity_penalty: float,
    ) -> dict[str, float]:
        return {
            "query_relevance": round(SCORE_WEIGHTS.query_relevance * query_raw, 4),
            "occasion": round(SCORE_WEIGHTS.occasion * occasion_raw, 4),
            "season": round(SCORE_WEIGHTS.season * season_raw, 4),
            "style_coherence": round(SCORE_WEIGHTS.style_coherence * style_raw, 4),
            "formality": round(SCORE_WEIGHTS.formality * formality_raw, 4),
            "fit_compatibility": round(SCORE_WEIGHTS.fit_compatibility * fit_raw, 4),
            "color_compatibility": round(SCORE_WEIGHTS.color_compatibility * color_raw, 4),
            "diversity_penalty": round(diversity_penalty, 4),
        }

    @staticmethod
    def _sum_without_diversity(weighted_breakdown: dict[str, float]) -> float:
        total = (
            weighted_breakdown["query_relevance"]
            + weighted_breakdown["occasion"]
            + weighted_breakdown["season"]
            + weighted_breakdown["style_coherence"]
            + weighted_breakdown["formality"]
            + weighted_breakdown["fit_compatibility"]
            + weighted_breakdown["color_compatibility"]
        )
        return _clamp(total)

    def _score_query_relevance_pair(
        self,
        *,
        upper: CoordinateCandidateItem,
        bottom: CoordinateCandidateItem,
        reason_tags: list[str],
    ) -> float:
        embedding_relevance = (
            _normalize_similarity(upper.retrieval_score) + _normalize_similarity(bottom.retrieval_score)
        ) / 2.0
        lexical_relevance = (self._query_overlap(upper) + self._query_overlap(bottom)) / 2.0
        pair_signal = self._pair_match_signal(upper=upper, bottom=bottom)
        if pair_signal >= 0.6:
            _append_reason(reason_tags, "match_reference_bonus")
        return _clamp((embedding_relevance * 0.72) + (lexical_relevance * 0.20) + (pair_signal * 0.08))

    def _score_query_relevance_single(self, *, item: CoordinateCandidateItem, reason_tags: list[str]) -> float:
        embedding_relevance = _normalize_similarity(item.retrieval_score)
        lexical_relevance = self._query_overlap(item)
        if lexical_relevance >= 0.5:
            _append_reason(reason_tags, "query_keyword_hit")
        return _clamp((embedding_relevance * 0.80) + (lexical_relevance * 0.20))

    def _score_occasion_pair(
        self,
        *,
        upper: CoordinateCandidateItem,
        bottom: CoordinateCandidateItem,
        reason_tags: list[str],
    ) -> float:
        if not self._requested_occasion:
            return 0.62

        upper_score = self._occasion_item_score(upper)
        bottom_score = self._occasion_item_score(bottom)
        combined = (upper_score + bottom_score) / 2.0
        if self._requested_occasion in {"office", "formal"} and (upper_score < 0.50 or bottom_score < 0.50):
            combined -= 0.15

        if combined >= 0.82:
            _append_reason(reason_tags, f"{self._requested_occasion}_match")
        elif combined >= 0.64:
            _append_reason(reason_tags, f"{self._requested_occasion}_soft_match")
        return _clamp(combined)

    def _score_occasion_single(self, *, item: CoordinateCandidateItem, reason_tags: list[str]) -> float:
        if not self._requested_occasion:
            return 0.62
        score = self._occasion_item_score(item)
        if score >= 0.80:
            _append_reason(reason_tags, f"{self._requested_occasion}_match")
        elif score >= 0.62:
            _append_reason(reason_tags, f"{self._requested_occasion}_soft_match")
        return _clamp(score)

    def _occasion_item_score(self, item: CoordinateCandidateItem) -> float:
        if not self._requested_occasion:
            return 0.62
        item_occasions = {str(v).strip().lower() for v in _as_list(item.metadata.get("occasion")) if str(v).strip()}
        if not item_occasions:
            return 0.36
        if self._requested_occasion in item_occasions:
            return 1.0

        compatibility = OCCASION_COMPATIBILITY.get(self._requested_occasion, {})
        best = max((compatibility.get(occ, 0.24) for occ in item_occasions), default=0.24)
        return _clamp(best)

    def _score_season_pair(
        self,
        *,
        upper: CoordinateCandidateItem,
        bottom: CoordinateCandidateItem,
        reason_tags: list[str],
    ) -> float:
        if not self._requested_season:
            return 0.60
        upper_score = self._season_item_score(upper)
        bottom_score = self._season_item_score(bottom)
        combined = (upper_score + bottom_score) / 2.0

        if combined >= 0.82:
            season_tag = _season_reason_tag(self._requested_season)
            if season_tag:
                _append_reason(reason_tags, season_tag)
        return _clamp(combined)

    def _score_season_single(self, *, item: CoordinateCandidateItem, reason_tags: list[str]) -> float:
        if not self._requested_season:
            return 0.60
        score = self._season_item_score(item)
        if score >= 0.82:
            season_tag = _season_reason_tag(self._requested_season)
            if season_tag:
                _append_reason(reason_tags, season_tag)
        return _clamp(score)

    def _season_item_score(self, item: CoordinateCandidateItem) -> float:
        if not self._requested_season:
            return 0.60
        season_set = {str(v).strip() for v in _as_list(item.metadata.get("season")) if str(v).strip()}
        if not season_set:
            return 0.36
        if self._requested_season in season_set or SEASON_ANY in season_set:
            return 1.0
        compatibility = SEASON_COMPATIBILITY.get(self._requested_season, {})
        best = max((compatibility.get(item_season, 0.24) for item_season in season_set), default=0.24)
        return _clamp(best)

    def _score_style_coherence(
        self,
        *,
        upper: CoordinateCandidateItem,
        bottom: CoordinateCandidateItem,
        reason_tags: list[str],
    ) -> float:
        upper_tags = self._style_tags(upper)
        bottom_tags = self._style_tags(bottom)
        if not upper_tags and not bottom_tags:
            return 0.55

        overlap = upper_tags & bottom_tags
        if overlap:
            preferred = sorted(overlap)[0]
            style_alias = STYLE_REASON_TAG.get(preferred, "shared")
            _append_reason(reason_tags, f"style_overlap_{style_alias}")
            return _clamp(0.82 + (0.06 * min(2, len(overlap))))

        best = 0.45
        best_pair: tuple[str, str] | None = None
        for u_tag in upper_tags:
            for b_tag in bottom_tags:
                key = tuple(sorted((u_tag, b_tag)))
                score = STYLE_COMPATIBILITY.get(key, 0.45)
                if score > best:
                    best = score
                    best_pair = key

        if best_pair:
            left = STYLE_REASON_TAG.get(best_pair[0], "mix")
            right = STYLE_REASON_TAG.get(best_pair[1], "mix")
            _append_reason(reason_tags, f"style_complementary_{left}_{right}")
        return _clamp(best)

    def _score_style_single(self, *, item: CoordinateCandidateItem, reason_tags: list[str]) -> float:
        tags = self._style_tags(item)
        if not tags:
            return 0.56
        richness = min(2, len(tags))
        score = 0.60 + (0.08 * richness)
        if self._requested_occasion:
            style_hint = {
                "office": {"\uc624\ud53c\uc2a4", "\ud3ec\uba40", "\ubbf8\ub2c8\uba40"},
                "formal": {"\ud3ec\uba40", "\uc624\ud53c\uc2a4", "\ubbf8\ub2c8\uba40"},
                "date": {"\ub370\uc774\ud2b8", "\ub85c\ub9e8\ud2f1", "\ubbf8\ub2c8\uba40"},
                "festival": {"\ud398\uc2a4\ud2f0\ubc8c", "\uc2a4\ud2b8\ub9bf", "\uce90\uc8fc\uc5bc"},
                "vacation": {"\ud734\uc591\uc9c0", "\uce90\uc8fc\uc5bc", "\ub370\uc77c\ub9ac"},
                "daily": {"\ub370\uc77c\ub9ac", "\uce90\uc8fc\uc5bc", "\ubbf8\ub2c8\uba40"},
            }
            preferred = style_hint.get(self._requested_occasion, set())
            if tags & preferred:
                score += 0.10
                _append_reason(reason_tags, "style_context_fit")
        return _clamp(score)

    def _score_formality_pair(
        self,
        *,
        upper: CoordinateCandidateItem,
        bottom: CoordinateCandidateItem,
        reason_tags: list[str],
    ) -> float:
        upper_formality = self._item_formality(upper)
        bottom_formality = self._item_formality(bottom)
        combined = (upper_formality + bottom_formality) / 2.0
        score = 1.0 - abs(combined - self._formality_target)

        if self._formality_target >= 0.75 and self._contains_relaxed_style(upper, bottom):
            score -= 0.12
        if self._formality_target <= 0.35 and combined > 0.78:
            score -= 0.08

        if score >= 0.80:
            if self._formality_target >= 0.70:
                _append_reason(reason_tags, "formal_balance")
            else:
                _append_reason(reason_tags, "relaxed_balance")
        return _clamp(score)

    def _score_formality_single(self, *, item: CoordinateCandidateItem, reason_tags: list[str]) -> float:
        score = 1.0 - abs(self._item_formality(item) - self._formality_target)
        if score >= 0.80:
            if self._formality_target >= 0.70:
                _append_reason(reason_tags, "formal_balance")
            else:
                _append_reason(reason_tags, "relaxed_balance")
        return _clamp(score)

    def _score_fit_compatibility(
        self,
        *,
        upper: CoordinateCandidateItem,
        bottom: CoordinateCandidateItem,
        reason_tags: list[str],
    ) -> float:
        upper_fit = _fit_group(str(upper.metadata.get("fit", "")))
        bottom_fit = _fit_group(str(bottom.metadata.get("fit", "")))
        score = FIT_COMPATIBILITY.get((upper_fit, bottom_fit))
        if score is None:
            score = FIT_COMPATIBILITY.get((bottom_fit, upper_fit), 0.66)

        if upper_fit == "loose" and bottom_fit == "loose" and self._formality_target >= 0.75:
            score -= 0.08

        if upper_fit == "loose" and bottom_fit == "slim":
            _append_reason(reason_tags, "balanced_fit_pair")
        elif upper_fit == "loose" and bottom_fit == "loose":
            _append_reason(reason_tags, "relaxed_fit_pair")
        elif score >= 0.82:
            _append_reason(reason_tags, "clean_fit_pair")
        return _clamp(score)

    def _score_fit_single(self, *, item: CoordinateCandidateItem, reason_tags: list[str]) -> float:
        fit_group = _fit_group(str(item.metadata.get("fit", "")))
        if self._formality_target >= 0.75:
            fit_score = {"slim": 0.84, "regular": 0.82, "crop": 0.78, "loose": 0.64, "jogger": 0.60, "aline": 0.72}.get(
                fit_group,
                0.68,
            )
            if fit_score >= 0.80:
                _append_reason(reason_tags, "formal_fit_line")
        else:
            fit_score = {"loose": 0.82, "jogger": 0.80, "regular": 0.74, "slim": 0.70, "crop": 0.76, "aline": 0.78}.get(
                fit_group,
                0.72,
            )
            if fit_score >= 0.80:
                _append_reason(reason_tags, "relaxed_fit_line")
        return _clamp(fit_score)

    def _score_color_compatibility(
        self,
        *,
        upper: CoordinateCandidateItem,
        bottom: CoordinateCandidateItem,
        reason_tags: list[str],
    ) -> float:
        upper_families = self._color_families(upper)
        bottom_families = self._color_families(bottom)
        if not upper_families or not bottom_families:
            return 0.60

        if upper_families == {"neutral"} and bottom_families == {"neutral"}:
            score = 0.92
            _append_reason(reason_tags, "neutral_color_pairing")
        elif "neutral" in upper_families or "neutral" in bottom_families:
            score = 0.86
            _append_reason(reason_tags, "neutral_accent_pairing")
        elif upper_families & bottom_families:
            score = 0.82
            _append_reason(reason_tags, "tone_harmony")
        elif ("blue" in upper_families and "earth" in bottom_families) or (
            "earth" in upper_families and "blue" in bottom_families
        ):
            score = 0.80
            _append_reason(reason_tags, "tone_harmony")
        else:
            score = 0.64
            _append_reason(reason_tags, "contrast_pairing")

        upper_tone = self._color_tone(upper)
        bottom_tone = self._color_tone(bottom)
        if upper_tone != "mid" and upper_tone == bottom_tone:
            score += 0.03
            _append_reason(reason_tags, "tone_harmony")
        return _clamp(score)

    def _score_color_single(self, *, item: CoordinateCandidateItem, reason_tags: list[str]) -> float:
        families = self._color_families(item)
        if not families:
            return 0.60

        if self._formality_target >= 0.75:
            if "neutral" in families:
                _append_reason(reason_tags, "neutral_color_pairing")
                return 0.82
            return 0.68

        if "neutral" in families and len(families) == 1:
            return 0.72
        _append_reason(reason_tags, "accent_ready")
        return 0.78

    def _query_overlap(self, item: CoordinateCandidateItem) -> float:
        if not self._query_tokens:
            return 0.50

        tokens = self._item_tokens(item)
        if not tokens:
            return 0.20

        overlap = len(self._query_tokens & tokens) / float(len(self._query_tokens))
        return _clamp(overlap * 1.35)

    def _pair_match_signal(self, *, upper: CoordinateCandidateItem, bottom: CoordinateCandidateItem) -> float:
        upper_match_text = " ".join(str(v).lower() for v in _as_list(upper.metadata.get("match")))
        bottom_match_text = " ".join(str(v).lower() for v in _as_list(bottom.metadata.get("match")))
        upper_name_tokens = _tokenize(str(upper.metadata.get("name", "")))
        bottom_name_tokens = _tokenize(str(bottom.metadata.get("name", "")))

        hits = 0
        if any(token in upper_match_text for token in bottom_name_tokens):
            hits += 1
        if any(token in bottom_match_text for token in upper_name_tokens):
            hits += 1

        if hits == 2:
            return 1.0
        if hits == 1:
            return 0.60
        return 0.0

    def _item_tokens(self, item: CoordinateCandidateItem) -> set[str]:
        product_id = item.product.product_id
        cached = self._item_token_cache.get(product_id)
        if cached is not None:
            return cached

        metadata = item.metadata
        parts: list[str] = [
            str(metadata.get("name", "")),
            str(metadata.get("desc", "")),
            str(metadata.get("fit", "")),
        ]
        for field in ("style_tags", "style_keywords", "match", "occasion", "season", "color", "material"):
            values = _as_list(metadata.get(field))
            if values:
                parts.extend(str(v) for v in values)

        tokens = _tokenize(" ".join(parts).lower())
        self._item_token_cache[product_id] = tokens
        return tokens

    def _style_tags(self, item: CoordinateCandidateItem) -> set[str]:
        return {str(tag).strip() for tag in _as_list(item.metadata.get("style_tags")) if str(tag).strip()}

    def _color_families(self, item: CoordinateCandidateItem) -> set[str]:
        color_text = " ".join(str(v).lower() for v in _as_list(item.metadata.get("color")))
        families: set[str] = set()
        if not color_text:
            return families

        if any(keyword in color_text for keyword in COLOR_NEUTRAL_KEYWORDS):
            families.add("neutral")
        if any(keyword in color_text for keyword in COLOR_BLUE_KEYWORDS):
            families.add("blue")
        if any(keyword in color_text for keyword in COLOR_EARTH_KEYWORDS):
            families.add("earth")
        if not families:
            families.add("accent")
        return families

    def _color_tone(self, item: CoordinateCandidateItem) -> str:
        color_text = " ".join(str(v).lower() for v in _as_list(item.metadata.get("color")))
        if COLOR_LIGHT_KEYWORD in color_text:
            return "light"
        if COLOR_DARK_KEYWORD in color_text:
            return "dark"
        return "mid"

    def _item_formality(self, item: CoordinateCandidateItem) -> float:
        tags = self._style_tags(item)
        if tags:
            values = [STYLE_FORMALITY.get(tag, 0.50) for tag in tags]
            base = sum(values) / float(len(values))
        else:
            base = 0.52

        fit_group = _fit_group(str(item.metadata.get("fit", "")))
        if fit_group in {"slim", "regular"}:
            base += 0.03
        elif fit_group in {"loose", "jogger"}:
            base -= 0.06
        return _clamp(base)

    def _contains_relaxed_style(self, upper: CoordinateCandidateItem, bottom: CoordinateCandidateItem) -> bool:
        relaxed_tags = {
            "\ud398\uc2a4\ud2f0\ubc8c",
            "\ud734\uc591\uc9c0",
            "\uc2a4\ud2b8\ub9bf",
            "\uc6d0\ub9c8\uc77c\uc6e8\uc5b4",
        }
        upper_tags = self._style_tags(upper)
        bottom_tags = self._style_tags(bottom)
        return bool((upper_tags | bottom_tags) & relaxed_tags)

    def _candidate_similarity(
        self,
        left: _ScoredCoordinateCandidate,
        right: _ScoredCoordinateCandidate,
    ) -> float:
        if left.type == "separate" and right.type == "separate":
            same_upper = left.upper and right.upper and left.upper.product.product_id == right.upper.product.product_id
            same_bottom = left.bottom and right.bottom and left.bottom.product.product_id == right.bottom.product.product_id
            if same_upper and same_bottom:
                return 1.0
            identity_score = 0.0
            if same_upper:
                identity_score = max(identity_score, 0.70)
            if same_bottom:
                identity_score = max(identity_score, 0.62)
            style_score = self._style_signature_similarity(left, right) * 0.40
            return _clamp(max(identity_score, style_score))

        if left.type == "overall" and right.type == "overall":
            same_overall = (
                left.overall
                and right.overall
                and left.overall.product.product_id == right.overall.product.product_id
            )
            if same_overall:
                return 1.0
            return _clamp(self._style_signature_similarity(left, right) * 0.50)

        return _clamp(self._style_signature_similarity(left, right) * 0.25)

    def _style_signature_similarity(
        self,
        left: _ScoredCoordinateCandidate,
        right: _ScoredCoordinateCandidate,
    ) -> float:
        left_tags = self._candidate_style_signature(left)
        right_tags = self._candidate_style_signature(right)
        if not left_tags or not right_tags:
            return 0.0
        union = left_tags | right_tags
        if not union:
            return 0.0
        return len(left_tags & right_tags) / float(len(union))

    def _candidate_style_signature(self, candidate: _ScoredCoordinateCandidate) -> set[str]:
        tags: set[str] = set()
        if candidate.upper:
            tags |= self._style_tags(candidate.upper)
        if candidate.bottom:
            tags |= self._style_tags(candidate.bottom)
        if candidate.overall:
            tags |= self._style_tags(candidate.overall)
        return tags

    def _detect_occasion(self) -> str | None:
        for token in self._query_tokens:
            mapped = QUERY_OCCASION_HINTS.get(token)
            if mapped:
                return mapped
        for hint, mapped in QUERY_OCCASION_HINTS.items():
            if hint in self._query:
                return mapped
        return None

    def _detect_season(self) -> str | None:
        for token in self._query_tokens:
            mapped = QUERY_SEASON_HINTS.get(token)
            if mapped:
                return mapped
        for hint, mapped in QUERY_SEASON_HINTS.items():
            if hint in self._query:
                return mapped
        return None


def _tokenize(text: str) -> set[str]:
    if not text:
        return set()
    return {token.strip().lower() for token in _TOKEN_PATTERN.findall(text.lower()) if token.strip()}


def _append_reason(reason_tags: list[str], tag: str) -> None:
    if tag and tag not in reason_tags:
        reason_tags.append(tag)


def _unique_tags(tags: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for tag in tags:
        if tag in seen:
            continue
        seen.add(tag)
        result.append(tag)
    return result


def _limit_reason_tags(tags: list[str], limit: int = 5) -> list[str]:
    return tags[:limit]


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _normalize_similarity(score: float) -> float:
    return _clamp((score + 1.0) / 2.0)


def _fit_group(fit_text: str) -> str:
    lowered = fit_text.strip().lower()
    if not lowered:
        return "unknown"

    for key, group in FIT_GROUP_ALIASES.items():
        if key in lowered:
            return group
    return "unknown"


def _season_reason_tag(season: str) -> str | None:
    mapping = {
        "\ubd04": "spring_match",
        "\uc5ec\ub984": "summer_match",
        "\uac00\uc744": "fall_match",
        "\uaca8\uc6b8": "winter_match",
        SEASON_ANY: "allseason_match",
    }
    return mapping.get(season)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))
