from __future__ import annotations

from typing import Any

_COMMON_MOJIBAKE_SEQUENCES = (
    "\u00ec\u00ba",
    "\u00ec\u00a3",
    "\u00ec\u0095",
    "\u00eb\u0082",
    "\u00ed\u0095",
    "\u00f0\u009f",
)
_MOJIBAKE_LEAD_CHARS = {
    "\u00ec",
    "\u00eb",
    "\u00ea",
    "\u00ed",
    "\u00f0",
    "\u00c3",
    "\u00c2",
}


def _contains_hangul(text: str) -> bool:
    return any("\uac00" <= ch <= "\ud7a3" for ch in text)


def looks_like_mojibake(s: str) -> bool:
    if not s:
        return False
    if _contains_hangul(s):
        return False

    sequence_hits = sum(1 for p in _COMMON_MOJIBAKE_SEQUENCES if p in s)
    lead_char_hits = sum(1 for ch in s if ch in _MOJIBAKE_LEAD_CHARS)
    latin1_supplement_hits = sum(1 for ch in s if 0x00C0 <= ord(ch) <= 0x00FF)
    continuation_hits = sum(1 for ch in s if 0x0080 <= ord(ch) <= 0x00BF)

    return (sequence_hits >= 1 and lead_char_hits >= 2) or (
        latin1_supplement_hits >= 3 and continuation_hits >= 3
    )


def fix_mojibake(s: str) -> str:
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def maybe_fix_korean_mojibake(s: str) -> str:
    if not s:
        return s

    fixed = fix_mojibake(s)
    if fixed != s and _contains_hangul(fixed):
        return fixed
    return s


def normalize_chat_reply(reply: str) -> str:
    return maybe_fix_korean_mojibake(reply)


def normalize_style_response(resp: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(resp)

    one_line = normalized.get("one_line")
    if isinstance(one_line, str):
        normalized["one_line"] = maybe_fix_korean_mojibake(one_line)

    reasons = normalized.get("reasons")
    if isinstance(reasons, list):
        normalized["reasons"] = [
            maybe_fix_korean_mojibake(item) if isinstance(item, str) else item
            for item in reasons
        ]

    tips = normalized.get("tips")
    if isinstance(tips, list):
        normalized["tips"] = [
            maybe_fix_korean_mojibake(item) if isinstance(item, str) else item for item in tips
        ]

    recommendations = normalized.get("recommendations")
    if isinstance(recommendations, list):
        normalized_recommendations: list[Any] = []
        for recommendation in recommendations:
            if not isinstance(recommendation, dict):
                normalized_recommendations.append(recommendation)
                continue

            recommendation_copy = dict(recommendation)
            item = recommendation_copy.get("item")
            why = recommendation_copy.get("why")

            if isinstance(item, str):
                recommendation_copy["item"] = maybe_fix_korean_mojibake(item)
            if isinstance(why, str):
                recommendation_copy["why"] = maybe_fix_korean_mojibake(why)

            normalized_recommendations.append(recommendation_copy)

        normalized["recommendations"] = normalized_recommendations

    return normalized
