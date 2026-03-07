from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.core.auth import require_api_key
from app.schemas.recommend import (
    RecommendFilters,
    RecommendOutfitResponse,
    RecommendRequest,
    RecommendSingleResponse,
)
from app.services.recommendation_service import RecommendationService, RecommendationServiceError

router = APIRouter()
logger = logging.getLogger("app.routes.recommend")


def get_recommendation_service(request: Request) -> RecommendationService:
    return request.app.state.recommendation_service


@router.post("/recommend", dependencies=[Depends(require_api_key)])
async def recommend(
    body: RecommendRequest,
    recommendation_service: RecommendationService = Depends(get_recommendation_service),
) -> JSONResponse:
    try:
        recommendation_service.validate_request_or_raise(body)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    filters = body.filters or RecommendFilters()
    response_filters: dict[str, str] = {}
    if body.mode == "overall":
        response_filters["category"] = "overall"
    elif filters.category and body.mode != "outfit":
        response_filters["category"] = filters.category
    if filters.gender:
        response_filters["gender"] = filters.gender
    if filters.season:
        response_filters["season"] = filters.season
    if filters.occasion:
        response_filters["occasion"] = filters.occasion

    try:
        if body.mode == "outfit":
            result = recommendation_service.recommend_outfit(body)
            payload: dict[str, Any] = {
                "query": body.query.strip(),
                "mode": "outfit",
                "top_k": body.top_k,
                "filters": response_filters,
                "coordinate_sets": [item.model_dump(mode="json") for item in result["coordinate_sets"]],
                "debug": result["debug"].model_dump(mode="json"),
                "upper_results": [item.model_dump(mode="json") for item in result.get("upper_results", [])],
                "bottom_results": [item.model_dump(mode="json") for item in result.get("bottom_results", [])],
            }
            validated = RecommendOutfitResponse.model_validate(payload)
        else:
            result = recommendation_service.recommend_single_or_overall(body)
            mode = "overall" if body.mode == "overall" else "single"
            payload = {
                "query": body.query.strip(),
                "mode": mode,
                "top_k": body.top_k,
                "filters": response_filters,
                "results": [item.model_dump(mode="json") for item in result["results"]],
            }
            validated = RecommendSingleResponse.model_validate(payload)
    except RecommendationServiceError as exc:
        logger.error("recommendation_failed", extra={"error": str(exc)})
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("recommendation_unexpected_failure")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"unexpected recommendation failure: {exc}",
        ) from exc

    return JSONResponse(
        content=validated.model_dump(mode="json"),
        media_type="application/json; charset=utf-8",
    )
