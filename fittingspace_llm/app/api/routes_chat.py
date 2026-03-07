from __future__ import annotations

import logging
import re
import time
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import require_api_key
from app.schemas.events import Language
from app.services.event_logger import EventLoggerService
from app.services.llm_client import LLMClientService, LLMProviderError
from app.services.metrics import MetricsService
from app.services.storage_blob import StorageUploadError
from app.services.text_fix import normalize_chat_reply

router = APIRouter()
logger = logging.getLogger("app.routes.chat")

_HANGUL_PATTERN = re.compile(r"[\uAC00-\uD7A3]")
_ASCII_ALPHA_PATTERN = re.compile(r"[A-Za-z]")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    user_id: str | None = None
    session_id: str | None = None


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: str
    trace_id: str
    request_id: str
    session_id: str
    latency_ms: int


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
    "/chat",
    response_model=ChatResponse,
    dependencies=[Depends(require_api_key)],
)
async def chat(
    body: ChatRequest,
    request: Request,
    event_logger: EventLoggerService = Depends(get_event_logger),
    metrics: MetricsService = Depends(get_metrics),
    llm_client: LLMClientService = Depends(get_llm_client),
) -> ChatResponse:
    request_id = getattr(request.state, "request_id", str(uuid4()))
    trace_id = uuid4()

    started_at = time.perf_counter()

    session_created = body.session_id is None
    session_id = body.session_id or str(uuid4())
    language = detect_language(body.message)
    message_length = len(body.message)

    await metrics.record_chat_request(str(trace_id))

    configured_provider, configured_model = llm_client.configured_target()

    events = [
        event_logger.create_envelope(
            event_name="fs.chat.session_started",
            request_id=request_id,
            trace_id=trace_id,
            user_id=body.user_id,
            session_id=session_id,
            language=language,
            payload={
                "entry_point": "poc",
                "session_created": session_created,
            },
        ),
        event_logger.create_envelope(
            event_name="fs.chat.user_message_sent",
            request_id=request_id,
            trace_id=trace_id,
            user_id=body.user_id,
            session_id=session_id,
            language=language,
            payload={
                "message_length": message_length,
                "intent": "poc",
            },
        ),
        event_logger.create_envelope(
            event_name="fs.ai.generation_started",
            request_id=request_id,
            trace_id=trace_id,
            user_id=body.user_id,
            session_id=session_id,
            language=language,
            payload={
                "provider": configured_provider,
                "model_or_deployment": configured_model,
            },
        ),
    ]

    try:
        generation = await llm_client.generate_reply(message=body.message, language=language)
    except LLMProviderError as exc:
        logger.error(
            "chat_generation_failed",
            extra={
                "request_id": request_id,
                "trace_id": str(trace_id),
                "provider": configured_provider,
                "error": str(exc),
            },
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"LLM generation failed: {exc}",
        ) from exc

    events.extend(
        [
            event_logger.create_envelope(
                event_name="fs.ai.generation_succeeded",
                request_id=request_id,
                trace_id=trace_id,
                user_id=body.user_id,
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
                user_id=body.user_id,
                session_id=session_id,
                language=language,
                payload={"reply_length": len(generation.reply)},
            ),
        ]
    )

    try:
        await event_logger.emit_many(events)
    except StorageUploadError as exc:
        logger.error(
            "chat_event_upload_failed",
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
        "chat_request_completed",
        extra={
            "request_id": request_id,
            "trace_id": str(trace_id),
            "latency_ms": total_latency_ms,
            "message_length": message_length,
            "language": language.value,
        },
    )

    reply = normalize_chat_reply(generation.reply)
    response = ChatResponse(
        reply=reply,
        trace_id=str(trace_id),
        request_id=request_id,
        session_id=session_id,
        latency_ms=total_latency_ms,
    )
    return JSONResponse(
        content=response.model_dump(mode="json"),
        media_type="application/json; charset=utf-8",
    )
