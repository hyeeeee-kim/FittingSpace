from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CoordinateScoreWeights:
    query_relevance: float = 0.35
    occasion: float = 0.15
    season: float = 0.10
    style_coherence: float = 0.12
    formality: float = 0.10
    fit_compatibility: float = 0.08
    color_compatibility: float = 0.08
    diversity_adjustment: float = 0.02


SCORE_WEIGHTS = CoordinateScoreWeights()

# Retrieve larger candidate pools than final top_k to build outfit combinations.
OUTFIT_CANDIDATE_POOL_MIN = 6
OUTFIT_CANDIDATE_POOL_MAX = 12
OUTFIT_CANDIDATE_POOL_MULTIPLIER = 4
OUTFIT_OVERALL_POOL_MIN = 3
OUTFIT_OVERALL_POOL_MAX = 8
OUTFIT_OVERALL_POOL_MULTIPLIER = 3

# Fallback tuning for sparse category candidates.
SPARSE_CATEGORY_THRESHOLD = 2
OVERALL_FALLBACK_BONUS = 0.05

OCCASION_COMPATIBILITY: dict[str, dict[str, float]] = {
    "office": {"office": 1.0, "formal": 0.88, "daily": 0.58, "date": 0.46, "festival": 0.20, "vacation": 0.16},
    "formal": {"formal": 1.0, "office": 0.84, "date": 0.52, "daily": 0.40, "festival": 0.18, "vacation": 0.14},
    "date": {"date": 1.0, "daily": 0.72, "office": 0.60, "vacation": 0.56, "formal": 0.54, "festival": 0.52},
    "daily": {"daily": 1.0, "date": 0.74, "office": 0.62, "vacation": 0.64, "festival": 0.56, "formal": 0.42},
    "festival": {"festival": 1.0, "daily": 0.68, "vacation": 0.62, "date": 0.58, "office": 0.22, "formal": 0.18},
    "vacation": {"vacation": 1.0, "daily": 0.74, "festival": 0.60, "date": 0.56, "office": 0.20, "formal": 0.16},
}

SEASON_ANY = "\uc0ac\uacc4\uc808"
SEASON_COMPATIBILITY: dict[str, dict[str, float]] = {
    "\ubd04": {"\ubd04": 1.0, "\uc5ec\ub984": 0.62, "\uac00\uc744": 0.74, "\uaca8\uc6b8": 0.34, SEASON_ANY: 1.0},
    "\uc5ec\ub984": {"\uc5ec\ub984": 1.0, "\ubd04": 0.62, "\uac00\uc744": 0.46, "\uaca8\uc6b8": 0.20, SEASON_ANY: 1.0},
    "\uac00\uc744": {"\uac00\uc744": 1.0, "\ubd04": 0.74, "\uaca8\uc6b8": 0.66, "\uc5ec\ub984": 0.42, SEASON_ANY: 1.0},
    "\uaca8\uc6b8": {"\uaca8\uc6b8": 1.0, "\uac00\uc744": 0.66, "\ubd04": 0.36, "\uc5ec\ub984": 0.20, SEASON_ANY: 1.0},
}

QUERY_OCCASION_HINTS: dict[str, str] = {
    "office": "office",
    "formal": "formal",
    "daily": "daily",
    "date": "date",
    "festival": "festival",
    "vacation": "vacation",
    "\ucd9c\uadfc": "office",
    "\ucd9c\uadfc\ub8e9": "office",
    "\ud3ec\uba40": "formal",
    "\ub370\uc77c\ub9ac": "daily",
    "\ub370\uc774\ud2b8": "date",
    "\ud398\uc2a4\ud2f0\ubc8c": "festival",
    "\ud734\uc591\uc9c0": "vacation",
}

QUERY_SEASON_HINTS: dict[str, str] = {
    "spring": "\ubd04",
    "summer": "\uc5ec\ub984",
    "fall": "\uac00\uc744",
    "autumn": "\uac00\uc744",
    "winter": "\uaca8\uc6b8",
    "allseason": SEASON_ANY,
    "\ubd04": "\ubd04",
    "\uc5ec\ub984": "\uc5ec\ub984",
    "\uac00\uc744": "\uac00\uc744",
    "\uaca8\uc6b8": "\uaca8\uc6b8",
    "\uc0ac\uacc4\uc808": SEASON_ANY,
}

OCCASION_FORMALITY_TARGET: dict[str, float] = {
    "formal": 0.92,
    "office": 0.78,
    "date": 0.60,
    "daily": 0.48,
    "festival": 0.30,
    "vacation": 0.26,
}

STYLE_FORMALITY: dict[str, float] = {
    "\ud3ec\uba40": 0.95,
    "\uc624\ud53c\uc2a4": 0.82,
    "\ubbf8\ub2c8\uba40": 0.68,
    "\ub808\uc774\uc5b4\ub4dc": 0.60,
    "\ub85c\ub9e8\ud2f1": 0.58,
    "\ub370\uc774\ud2b8": 0.56,
    "\ub370\uc77c\ub9ac": 0.44,
    "\uce90\uc8fc\uc5bc": 0.36,
    "\uc2a4\ud2b8\ub9bf": 0.30,
    "\ub370\ub2d8": 0.34,
    "\ud398\uc2a4\ud2f0\ubc8c": 0.24,
    "\ud734\uc591\uc9c0": 0.22,
    "\uc6d0\ub9c8\uc77c\uc6e8\uc5b4": 0.20,
}

STYLE_REASON_TAG: dict[str, str] = {
    "\ud3ec\uba40": "formal",
    "\uc624\ud53c\uc2a4": "office",
    "\ubbf8\ub2c8\uba40": "minimal",
    "\ub808\uc774\uc5b4\ub4dc": "layered",
    "\ub85c\ub9e8\ud2f1": "romantic",
    "\ub370\uc774\ud2b8": "date",
    "\ub370\uc77c\ub9ac": "daily",
    "\uce90\uc8fc\uc5bc": "casual",
    "\uc2a4\ud2b8\ub9bf": "street",
    "\ub370\ub2d8": "denim",
    "\ud398\uc2a4\ud2f0\ubc8c": "festival",
    "\ud734\uc591\uc9c0": "vacation",
    "\uc6d0\ub9c8\uc77c\uc6e8\uc5b4": "one_mile",
}

STYLE_COMPATIBILITY: dict[tuple[str, str], float] = {
    ("\ubbf8\ub2c8\uba40", "\uc624\ud53c\uc2a4"): 0.92,
    ("\ubbf8\ub2c8\uba40", "\ud3ec\uba40"): 0.92,
    ("\uc624\ud53c\uc2a4", "\ud3ec\uba40"): 0.94,
    ("\uce90\uc8fc\uc5bc", "\uc2a4\ud2b8\ub9bf"): 0.86,
    ("\ub370\uc774\ud2b8", "\ub85c\ub9e8\ud2f1"): 0.88,
    ("\ub370\uc77c\ub9ac", "\uce90\uc8fc\uc5bc"): 0.82,
    ("\ud734\uc591\uc9c0", "\uce90\uc8fc\uc5bc"): 0.78,
    ("\ud398\uc2a4\ud2f0\ubc8c", "\uc2a4\ud2b8\ub9bf"): 0.84,
    ("\ubbf8\ub2c8\uba40", "\ub370\uc774\ud2b8"): 0.72,
    ("\ub370\ub2d8", "\uce90\uc8fc\uc5bc"): 0.80,
    ("\ub370\ub2d8", "\uc2a4\ud2b8\ub9bf"): 0.82,
    ("\ub808\uc774\uc5b4\ub4dc", "\ubbf8\ub2c8\uba40"): 0.74,
    ("\ub370\uc77c\ub9ac", "\uc2a4\ud2b8\ub9bf"): 0.76,
}

FIT_GROUP_ALIASES: dict[str, str] = {
    "\uc2ac\ub9bc": "slim",
    "\ub808\uade4\ub7ec": "regular",
    "\uc2a4\ud2b8\ub808\uc774\ud2b8": "regular",
    "\ub8e8\uc988\ud54f": "loose",
    "\ub8e8\uc988": "loose",
    "\uc624\ubc84\uc0ac\uc774\uc988": "loose",
    "\uc640\uc774\ub4dc": "loose",
    "\uc870\uac70": "jogger",
    "a\ub77c\uc778": "aline",
    "\ud06c\ub86d": "crop",
}

FIT_COMPATIBILITY: dict[tuple[str, str], float] = {
    ("regular", "regular"): 0.90,
    ("regular", "slim"): 0.86,
    ("regular", "loose"): 0.80,
    ("regular", "jogger"): 0.74,
    ("slim", "regular"): 0.86,
    ("slim", "slim"): 0.84,
    ("slim", "loose"): 0.76,
    ("slim", "jogger"): 0.68,
    ("loose", "regular"): 0.82,
    ("loose", "slim"): 0.88,
    ("loose", "loose"): 0.62,
    ("loose", "jogger"): 0.72,
    ("crop", "regular"): 0.82,
    ("crop", "slim"): 0.86,
    ("crop", "loose"): 0.78,
}

COLOR_NEUTRAL_KEYWORDS = {
    "\ube14\ub799",
    "\ud654\uc774\ud2b8",
    "\uadf8\ub808\uc774",
    "\ubca0\uc774\uc9c0",
    "\ud06c\ub9bc",
    "\ube0c\ub77c\uc6b4",
    "\ub124\uc774\ube44",
}
COLOR_BLUE_KEYWORDS = {"\ube14\ub8e8", "\ub370\ub2d8", "\uc9c4\uccad"}
COLOR_EARTH_KEYWORDS = {"\ubca0\uc774\uc9c0", "\ud06c\ub9bc", "\ube0c\ub77c\uc6b4"}
COLOR_LIGHT_KEYWORD = "\ub77c\uc774\ud2b8"
COLOR_DARK_KEYWORD = "\ub2e4\ud06c"
