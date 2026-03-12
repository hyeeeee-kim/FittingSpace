from __future__ import annotations

import logging
import re
import time
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.core.auth import require_api_key
from app.schemas.events import Language
from app.schemas.recommend import RecommendFilters, RecommendRequest
from app.schemas.style import StyleChatRequest, StyleChatResponse, style_payload_response_dict
from app.services.event_logger import EventLoggerService
from app.services.llm_client import LLMClientService, LLMProviderError
from app.services.metrics import MetricsService
from app.services.recommendation_service import RecommendationService
from app.services.storage_blob import StorageUploadError
from app.services.text_fix import normalize_style_response

router = APIRouter()
logger = logging.getLogger("app.routes.style")

_HANGUL_PATTERN = re.compile(r"[\uAC00-\uD7A3]")
_ASCII_ALPHA_PATTERN = re.compile(r"[A-Za-z]")


def detect_language(message: str) -> Language:
    if _HANGUL_PATTERN.search(message):
        return Language.ko
    if _ASCII_ALPHA_PATTERN.search(message):
        return Language.en
    return Language.unknown


def get_event_logger(request: Request) -> EventLoggerService:
    return request.app.state.event_logger


def get_metrics(request: Request) -> MetricsService:
    return request.app.state.metrics


def get_llm_client(request: Request) -> LLMClientService:
    return request.app.state.llm_client


def get_recommendation_service(request: Request) -> RecommendationService:
    return request.app.state.recommendation_service


def _minimal_change_category(action: str) -> str | None:
    if action == "replace_upper":
        return "upper"
    if action == "replace_bottom":
        return "bottom"
    if action == "replace_with_overall":
        return "overall"
    return None


def _enrich_minimal_change_product(
    *,
    payload: dict[str, object],
    body: StyleChatRequest,
    recommendation_service: RecommendationService,
) -> dict[str, object]:
    minimal_change = payload.get("minimal_change")
    if not isinstance(minimal_change, dict):
        return payload

    action = str(minimal_change.get("action") or "").strip()
    category = _minimal_change_category(action)
    if not category:
        return payload

    occasion = ""
    primary_tpo = payload.get("tpo")
    if isinstance(primary_tpo, dict):
        primary_bucket = primary_tpo.get("primary")
        if isinstance(primary_bucket, list) and primary_bucket:
            first_primary = primary_bucket[0]
            if isinstance(first_primary, dict):
                occasion = str(first_primary.get("label") or "").strip()
    if not occasion:
        occasion = str(body.context.occasion or "").strip().lower()

    filters = RecommendFilters(
        category=category,
        gender=str(body.context.gender or "").strip().lower() or None,
        season=str(body.context.season or "").strip() or None,
        occasion=occasion or None,
    )
    query_bits = [
        occasion,
        str(minimal_change.get("expected_effect") or "").strip(),
        category,
        "minimal change",
    ]
    query = " ".join(bit for bit in query_bits if bit).strip() or "minimal change recommendation"
    mode = "overall" if category == "overall" else "single"

    try:
        recommendation_request = RecommendRequest(query=query, mode=mode, top_k=1, filters=filters)
        recommendation_service.validate_request_or_raise(recommendation_request)
        result = recommendation_service.recommend_single_or_overall(recommendation_request)
        first_result = ((result.get("results") or [None])[0]) if isinstance(result, dict) else None
    except Exception:  # noqa: BLE001
        return payload

    if first_result is None:
        return payload

    product_id = getattr(first_result, "product_id", None)
    if not product_id and isinstance(first_result, dict):
        product_id = first_result.get("product_id")
    if not isinstance(product_id, str) or not product_id.strip():
        return payload

    minimal_change["product_id"] = product_id.strip()
    payload["minimal_change"] = minimal_change
    return payload


@router.post(
    "/chat/style",
    response_model=StyleChatResponse,
    dependencies=[Depends(require_api_key)],
)
async def chat_style(
    body: StyleChatRequest,
    request: Request,
    event_logger: EventLoggerService = Depends(get_event_logger),
    metrics: MetricsService = Depends(get_metrics),
    llm_client: LLMClientService = Depends(get_llm_client),
    recommendation_service: RecommendationService = Depends(get_recommendation_service),
) -> StyleChatResponse:
    request_id = getattr(request.state, "request_id", str(uuid4()))
    trace_id: UUID = body.trace_id or uuid4()
    session_created = body.session_id is None
    session_id = str(body.session_id or uuid4())
    language = detect_language(body.message)
    message_length = len(body.message)

    image_urls = body.images.image_urls_for_model()
    image_types_present = body.images.image_types_present()
    image_count = len(image_urls)

    started_at = time.perf_counter()
    await metrics.record_chat_request(str(trace_id))

    configured_provider, configured_model = llm_client.configured_target()
    events = [
        event_logger.create_envelope(
            event_name="fs.chat.session_started",
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            language=language,
            payload={
                "entry_point": "style_eval",
                "session_created": session_created,
            },
        ),
        event_logger.create_envelope(
            event_name="fs.chat.user_message_sent",
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            language=language,
            payload={
                "message_length": message_length,
                "intent": "style_eval",
            },
        ),
        event_logger.create_envelope(
            event_name="fs.ai.generation_started",
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            language=language,
            payload={
                "provider": configured_provider,
                "model_or_deployment": configured_model,
                "has_images": image_count > 0,
                "image_count": image_count,
            },
        ),
    ]

    try:
        generation = await llm_client.generate_style_evaluation(
            message=body.message,
            language=language,
            image_urls=image_urls,
            context=body.context.clean_dict(),
        )
    except LLMProviderError as exc:
        logger.error(
            "style_generation_failed",
            extra={
                "request_id": request_id,
                "trace_id": str(trace_id),
                "provider": configured_provider,
                "image_count": image_count,
                "error": str(exc),
            },
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"LLM generation failed: {exc}",
        ) from exc

    payload_with_product = generation.payload.model_dump(mode="json")
    payload_with_product = _enrich_minimal_change_product(
        payload=payload_with_product,
        body=body,
        recommendation_service=recommendation_service,
    )

    style_scored_payload: dict[str, object] = {
        "style_score": generation.payload.style_score,
        "image_types_present": image_types_present,
        "minimal_change_action": payload_with_product.get("minimal_change", {}).get("action")
        if isinstance(payload_with_product.get("minimal_change"), dict)
        else None,
    }
    if generation.payload.confidence is not None:
        style_scored_payload["confidence"] = generation.payload.confidence

    events.extend(
        [
            event_logger.create_envelope(
                event_name="fs.ai.generation_succeeded",
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                language=language,
                payload={
                    "provider": generation.provider,
                    "model_or_deployment": generation.model_or_deployment,
                    "latency_ms": generation.latency_ms,
                    "tokens_in": generation.tokens_in,
                    "tokens_out": generation.tokens_out,
                },
            ),
            event_logger.create_envelope(
                event_name="fs.chat.assistant_message_received",
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                language=language,
                payload={"reply_length": generation.reply_length},
            ),
            event_logger.create_envelope(
                event_name="fs.fit.style_scored",
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                language=language,
                payload=style_scored_payload,
            ),
        ]
    )

    try:
        await event_logger.emit_many(events)
    except StorageUploadError as exc:
        logger.error(
            "style_event_upload_failed",
            extra={
                "request_id": request_id,
                "trace_id": str(trace_id),
                "error": str(exc),
            },
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Event storage unavailable: {exc}",
        ) from exc

    total_latency_ms = int((time.perf_counter() - started_at) * 1000)
    logger.info(
        "style_request_completed",
        extra={
            "request_id": request_id,
            "trace_id": str(trace_id),
            "latency_ms": total_latency_ms,
            "message_length": message_length,
            "image_count": image_count,
            "language": language.value,
        },
    )

    style_resp: dict[str, object] = {
        "trace_id": str(trace_id),
        "request_id": request_id,
        "session_id": session_id,
        "latency_ms": total_latency_ms,
        **style_payload_response_dict(generation.payload),
    }
    style_resp.update(payload_with_product)
    style_resp = normalize_style_response(style_resp)
    validated_response = StyleChatResponse.model_validate(style_resp)
    return JSONResponse(
        content=validated_response.model_dump(mode="json"),
        media_type="application/json; charset=utf-8",
    )
