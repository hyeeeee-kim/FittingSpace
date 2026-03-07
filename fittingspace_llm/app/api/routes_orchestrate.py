from __future__ import annotations

import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.core.auth import require_api_key
from app.schemas.orchestrate import OrchestrateRequest
from app.services.llm_client import LLMProviderError
from app.services.orchestrator_service import OrchestratorService, OrchestratorValidationError
from app.services.recommendation_service import RecommendationServiceError
from app.services.storage_blob import StorageUploadError

router = APIRouter()
logger = logging.getLogger("app.routes.orchestrate")


def get_orchestrator_service(request: Request) -> OrchestratorService:
    return request.app.state.orchestrator_service


@router.post("/chat/orchestrate", dependencies=[Depends(require_api_key)])
async def chat_orchestrate(
    body: OrchestrateRequest,
    request: Request,
    orchestrator_service: OrchestratorService = Depends(get_orchestrator_service),
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", str(uuid4()))
    try:
        response = await orchestrator_service.orchestrate(body, request_id=request_id)
    except OrchestratorValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"LLM generation failed: {exc}",
        ) from exc
    except RecommendationServiceError as exc:
        logger.error("orchestrate_recommendation_failed", extra={"error": str(exc)})
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
    except StorageUploadError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Event storage unavailable: {exc}",
        ) from exc
    except Exception as exc:
        logger.exception("orchestrate_unexpected_failure")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"unexpected orchestrate failure: {exc}",
        ) from exc

    return JSONResponse(
        content=response.model_dump(mode="json"),
        media_type="application/json; charset=utf-8",
    )
