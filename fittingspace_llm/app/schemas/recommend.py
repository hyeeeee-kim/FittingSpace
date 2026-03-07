from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RecommendFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str | None = None
    gender: str | None = None
    season: str | None = None
    occasion: str | None = None


class RecommendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    mode: str = "single"
    top_k: int = 5
    filters: RecommendFilters | None = None


class RecommendImageItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    container: str
    blob: str
    role: str
    sas_url: str


class RecommendProductResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rank: int
    product_id: str
    name: str
    category_code: str
    category_label: str
    score: float
    style_tags: list[str] = Field(default_factory=list)
    occasion: list[str] = Field(default_factory=list)
    thumbnail_url: str | None = None
    images: list[RecommendImageItem] = Field(default_factory=list)


class RecommendSingleResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    mode: Literal["single", "overall"]
    top_k: int
    filters: dict[str, str]
    results: list[RecommendProductResult]


class RecommendOutfitResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    mode: Literal["outfit"]
    top_k: int
    filters: dict[str, str]
    coordinate_sets: list["RecommendCoordinateSet"] = Field(default_factory=list)
    debug: "RecommendOutfitDebug"
    # Backward-compatible fields kept for older clients.
    upper_results: list[RecommendProductResult] | None = None
    bottom_results: list[RecommendProductResult] | None = None


class RecommendScoreBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_relevance: float
    occasion: float
    season: float
    style_coherence: float
    formality: float
    fit_compatibility: float
    color_compatibility: float
    diversity_penalty: float


class RecommendCoordinateSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rank: int
    score: float
    score_breakdown: RecommendScoreBreakdown
    type: Literal["separate", "overall"]
    upper: RecommendProductResult | None = None
    bottom: RecommendProductResult | None = None
    overall: RecommendProductResult | None = None
    reason_tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_type_specific_items(self) -> "RecommendCoordinateSet":
        if self.type == "separate":
            if self.upper is None or self.bottom is None:
                raise ValueError("separate coordinate set requires both upper and bottom")
            if self.overall is not None:
                raise ValueError("separate coordinate set cannot include overall item")
        else:
            if self.overall is None:
                raise ValueError("overall coordinate set requires overall item")
            if self.upper is not None or self.bottom is not None:
                raise ValueError("overall coordinate set cannot include upper or bottom items")
        return self


class RecommendOutfitDebug(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upper_candidate_count: int
    bottom_candidate_count: int
    overall_candidate_count: int
    combination_count: int
