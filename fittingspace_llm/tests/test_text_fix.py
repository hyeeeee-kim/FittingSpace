from __future__ import annotations

from app.services.text_fix import maybe_fix_korean_mojibake, normalize_style_response


def test_maybe_fix_korean_mojibake_fixes_known_pattern() -> None:
    original = "\uce90\uc8fc\uc5bc \uc2a4\ud0c0\uc77c \ucd94\ucc9c"
    mojibake = original.encode("utf-8").decode("latin-1")
    assert maybe_fix_korean_mojibake(mojibake) == original


def test_maybe_fix_korean_mojibake_keeps_ascii() -> None:
    text = "Hello style recommendation"
    assert maybe_fix_korean_mojibake(text) == text


def test_maybe_fix_korean_mojibake_requires_hangul_after_decode() -> None:
    text = "caf\u00c3\u00a9"
    assert maybe_fix_korean_mojibake(text) == text


def test_normalize_style_response_fixes_nested_fields() -> None:
    one_line = "\uc804\uccb4 \uade0\ud615\uc774 \uc88b\uc2b5\ub2c8\ub2e4."
    reason = "\uc0c9\uc0c1 \uc870\ud569\uc774 \uc548\uc815\uc801\uc785\ub2c8\ub2e4."
    tip = "\uc2e0\ubc1c \ud1a4\uc744 \ub9de\ucd94\uba74 \ub354 \uae54\ub054\ud569\ub2c8\ub2e4."
    item = "\ub85c\ud37c"
    why = "\uc804\uccb4 \ubc38\ub7f0\uc2a4\ub97c \uc720\uc9c0\ud569\ub2c8\ub2e4."

    response = {
        "trace_id": "t",
        "request_id": "r",
        "session_id": "s",
        "style_score": 8.2,
        "one_line": one_line.encode("utf-8").decode("latin-1"),
        "reasons": [reason.encode("utf-8").decode("latin-1")],
        "tips": [tip.encode("utf-8").decode("latin-1")],
        "recommendations": [
            {
                "item": item.encode("utf-8").decode("latin-1"),
                "why": why.encode("utf-8").decode("latin-1"),
            }
        ],
        "latency_ms": 10,
    }

    normalized = normalize_style_response(response)

    assert normalized["one_line"] == one_line
    assert normalized["reasons"] == [reason]
    assert normalized["tips"] == [tip]
    assert normalized["recommendations"] == [{"item": item, "why": why}]
