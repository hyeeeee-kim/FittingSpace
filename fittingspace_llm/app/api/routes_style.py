from __future__ import annotations

import logging
import re
import time
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.core.auth import require_api_key
from app.schemas.events import Language
from app.schemas.style import StyleChatRequest, StyleChatResponse, style_payload_response_dict
from app.services.event_logger import EventLoggerService
from app.services.llm_client import LLMClientService, LLMProviderError
from app.services.metrics import MetricsService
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

    style_scored_payload: dict[str, object] = {
        "style_score": generation.payload.style_score,
        "image_types_present": image_types_present,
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
    style_resp = normalize_style_response(style_resp)
    validated_response = StyleChatResponse.model_validate(style_resp)
    return JSONResponse(
        content=validated_response.model_dump(mode="json"),
        media_type="application/json; charset=utf-8",
    )
