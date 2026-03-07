from __future__ import annotations

from app.schemas.recommend import RecommendProductResult
from app.services.coordinate_engine import CoordinateCandidateItem, CoordinateEngine

SPRING = "\ubd04"
FALL = "\uac00\uc744"
MINIMAL = "\ubbf8\ub2c8\uba40"
OFFICE = "\uc624\ud53c\uc2a4"
FORMAL = "\ud3ec\uba40"
CASUAL = "\uce90\uc8fc\uc5bc"
STREET = "\uc2a4\ud2b8\ub9bf"
VACATION = "\ud734\uc591\uc9c0"


def _candidate(
    *,
    product_id: str,
    category: str,
    retrieval_score: float,
    style_tags: list[str],
    occasion: list[str],
    season: list[str],
    fit: str,
    color: list[str],
    match: list[str] | None = None,
) -> CoordinateCandidateItem:
    result = RecommendProductResult(
        rank=1,
        product_id=product_id,
        name=product_id,
        category_code=category,
        category_label=category,
        score=round(retrieval_score, 4),
        style_tags=style_tags,
        occasion=occasion,
        thumbnail_url=None,
        images=[],
    )
    metadata = {
        "product_id": product_id,
        "category_code": category,
        "name": product_id,
        "desc": f"{product_id} desc",
        "style_tags": style_tags,
        "style_keywords": [",".join(style_tags)],
        "occasion": occasion,
        "season": season,
        "fit": fit,
        "color": color,
        "material": ["cotton"],
        "match": match or [],
    }
    return CoordinateCandidateItem(product=result, metadata=metadata, retrieval_score=retrieval_score)


def test_coordinate_generation_and_score_ordering() -> None:
    upper = [
        _candidate(
            product_id="upper_a",
            category="upper",
            retrieval_score=0.91,
            style_tags=[MINIMAL, OFFICE],
            occasion=["office", "daily"],
            season=[SPRING, FALL],
            fit="\ub808\uade4\ub7ec",
            color=["\ub124\uc774\ube44"],
            match=["bottom_a", "slacks"],
        ),
        _candidate(
            product_id="upper_b",
            category="upper",
            retrieval_score=0.82,
            style_tags=[MINIMAL, FORMAL],
            occasion=["office", "formal"],
            season=[SPRING, FALL],
            fit="\uc2ac\ub9bc",
            color=["\uadf8\ub808\uc774"],
        ),
    ]
    bottom = [
        _candidate(
            product_id="bottom_a",
            category="bottom",
            retrieval_score=0.89,
            style_tags=[OFFICE, FORMAL, MINIMAL],
            occasion=["office", "formal"],
            season=[SPRING, FALL],
            fit="\uc2a4\ud2b8\ub808\uc774\ud2b8",
            color=["\ubca0\uc774\uc9c0"],
            match=["upper_a", "shirt"],
        ),
        _candidate(
            product_id="bottom_b",
            category="bottom",
            retrieval_score=0.78,
            style_tags=[CASUAL],
            occasion=["daily"],
            season=[SPRING],
            fit="\ub8e8\uc988\ud54f",
            color=["\ube14\ub799"],
        ),
    ]
    overall = [
        _candidate(
            product_id="overall_a",
            category="overall",
            retrieval_score=0.62,
            style_tags=[MINIMAL, OFFICE],
            occasion=["office"],
            season=[SPRING],
            fit="\ub8e8\uc988",
            color=["\ube14\ub799"],
        )
    ]

    engine = CoordinateEngine(
        query="spring office outfit recommendation",
        top_k=3,
        requested_occasion="office",
        requested_season=SPRING,
    )
    sets, debug = engine.build_coordinate_sets(
        upper_candidates=upper,
        bottom_candidates=bottom,
        overall_candidates=overall,
    )

    assert debug["combination_count"] == 4
    assert len(sets) == 3
    assert sets[0]["score"] >= sets[1]["score"] >= sets[2]["score"]
    assert sets[0]["type"] == "separate"
    assert "score_breakdown" in sets[0]
    assert "query_relevance" in sets[0]["score_breakdown"]
    assert sets[0]["score_breakdown"]["diversity_penalty"] <= 0


def test_sparse_bottom_fallback_promotes_overall() -> None:
    upper = [
        _candidate(
            product_id="upper_a",
            category="upper",
            retrieval_score=0.86,
            style_tags=[MINIMAL, OFFICE],
            occasion=["office"],
            season=[SPRING],
            fit="\ub808\uade4\ub7ec",
            color=["\uadf8\ub808\uc774"],
        ),
        _candidate(
            product_id="upper_b",
            category="upper",
            retrieval_score=0.84,
            style_tags=[CASUAL],
            occasion=["daily"],
            season=[SPRING],
            fit="\ub8e8\uc988\ud54f",
            color=["\ud654\uc774\ud2b8"],
        ),
    ]
    bottom = [
        _candidate(
            product_id="bottom_only",
            category="bottom",
            retrieval_score=0.60,
            style_tags=[STREET],
            occasion=["daily"],
            season=[SPRING],
            fit="\ub8e8\uc988\ud54f",
            color=["\ube14\ub8e8"],
        )
    ]
    overall = [
        _candidate(
            product_id="overall_strong",
            category="overall",
            retrieval_score=0.89,
            style_tags=[MINIMAL, OFFICE],
            occasion=["office", "formal"],
            season=[SPRING],
            fit="\ub8e8\uc988",
            color=["\ube14\ub799"],
        )
    ]

    engine = CoordinateEngine(
        query="spring office recommendation",
        top_k=2,
        requested_occasion="office",
        requested_season=SPRING,
    )
    sets, _ = engine.build_coordinate_sets(
        upper_candidates=upper,
        bottom_candidates=bottom,
        overall_candidates=overall,
    )

    assert any(item["type"] == "overall" for item in sets)
    assert any("overall_fallback" in item["reason_tags"] for item in sets if item["type"] == "overall")


def test_diversity_reranking_avoids_repeated_top_upper() -> None:
    upper = [
        _candidate(
            product_id="upper_main",
            category="upper",
            retrieval_score=0.90,
            style_tags=[MINIMAL, OFFICE],
            occasion=["office"],
            season=[SPRING],
            fit="\ub808\uade4\ub7ec",
            color=["\ub124\uc774\ube44"],
        ),
        _candidate(
            product_id="upper_alt",
            category="upper",
            retrieval_score=0.89,
            style_tags=[MINIMAL, OFFICE],
            occasion=["office"],
            season=[SPRING],
            fit="\ub808\uade4\ub7ec",
            color=["\uadf8\ub808\uc774"],
        ),
    ]
    bottom = [
        _candidate(
            product_id="bottom_1",
            category="bottom",
            retrieval_score=0.90,
            style_tags=[MINIMAL, OFFICE],
            occasion=["office"],
            season=[SPRING],
            fit="\uc2a4\ud2b8\ub808\uc774\ud2b8",
            color=["\ubca0\uc774\uc9c0"],
        ),
        _candidate(
            product_id="bottom_2",
            category="bottom",
            retrieval_score=0.89,
            style_tags=[MINIMAL, OFFICE],
            occasion=["office"],
            season=[SPRING],
            fit="\uc2a4\ud2b8\ub808\uc774\ud2b8",
            color=["\ube14\ub799"],
        ),
    ]

    engine = CoordinateEngine(
        query="office look",
        top_k=3,
        requested_occasion="office",
        requested_season=SPRING,
    )
    sets, _ = engine.build_coordinate_sets(
        upper_candidates=upper,
        bottom_candidates=bottom,
        overall_candidates=[],
    )

    top_two_upper_ids = [
        item["upper"].product_id
        for item in sets[:2]
        if item["type"] == "separate" and item.get("upper") is not None
    ]
    assert len(set(top_two_upper_ids)) == 2


def test_overall_can_win_against_weak_pairings() -> None:
    upper = [
        _candidate(
            product_id="upper_weak",
            category="upper",
            retrieval_score=0.40,
            style_tags=[CASUAL, STREET],
            occasion=["festival"],
            season=[SPRING],
            fit="\uc624\ubc84\uc0ac\uc774\uc988",
            color=["\ube14\ub8e8"],
        )
    ]
    bottom = [
        _candidate(
            product_id="bottom_weak",
            category="bottom",
            retrieval_score=0.42,
            style_tags=[VACATION],
            occasion=["vacation"],
            season=[SPRING],
            fit="\ub8e8\uc988\ud54f",
            color=["\ube14\ub8e8"],
        )
    ]
    overall = [
        _candidate(
            product_id="overall_best",
            category="overall",
            retrieval_score=0.96,
            style_tags=[MINIMAL, OFFICE, FORMAL],
            occasion=["office", "formal"],
            season=[SPRING, FALL],
            fit="\ub8e8\uc988",
            color=["\ube14\ub799"],
        )
    ]

    engine = CoordinateEngine(
        query="formal office recommendation",
        top_k=1,
        requested_occasion="formal",
        requested_season=SPRING,
    )
    sets, _ = engine.build_coordinate_sets(
        upper_candidates=upper,
        bottom_candidates=bottom,
        overall_candidates=overall,
    )

    assert sets[0]["type"] == "overall"
    assert sets[0]["overall"].product_id == "overall_best"


def test_coordinate_engine_is_deterministic() -> None:
    upper = [
        _candidate(
            product_id="upper_a",
            category="upper",
            retrieval_score=0.87,
            style_tags=[MINIMAL, OFFICE],
            occasion=["office"],
            season=[SPRING],
            fit="\ub808\uade4\ub7ec",
            color=["\ub124\uc774\ube44"],
        )
    ]
    bottom = [
        _candidate(
            product_id="bottom_a",
            category="bottom",
            retrieval_score=0.85,
            style_tags=[MINIMAL],
            occasion=["office"],
            season=[SPRING],
            fit="\uc2ac\ub9bc",
            color=["\ubca0\uc774\uc9c0"],
        )
    ]
    overall = [
        _candidate(
            product_id="overall_a",
            category="overall",
            retrieval_score=0.80,
            style_tags=[MINIMAL, OFFICE],
            occasion=["office"],
            season=[SPRING],
            fit="\ub8e8\uc988",
            color=["\ube14\ub799"],
        )
    ]

    engine = CoordinateEngine(
        query="office spring look",
        top_k=2,
        requested_occasion="office",
        requested_season=SPRING,
    )
    first_sets, first_debug = engine.build_coordinate_sets(
        upper_candidates=upper,
        bottom_candidates=bottom,
        overall_candidates=overall,
    )
    second_sets, second_debug = engine.build_coordinate_sets(
        upper_candidates=upper,
        bottom_candidates=bottom,
        overall_candidates=overall,
    )

    assert first_debug == second_debug
    assert first_sets == second_sets
