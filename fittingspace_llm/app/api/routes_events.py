from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Request
from pydantic import ValidationError

from app.core.auth import require_api_key
from app.schemas.events import EventEnvelope
from app.services.event_logger import EventLoggerService
from app.services.metrics import MetricsService
from app.services.storage_blob import StorageUploadError

router = APIRouter()


def get_event_logger(request: Request) -> EventLoggerService:
    return request.app.state.event_logger


def get_metrics(request: Request) -> MetricsService:
    return request.app.state.metrics


def normalize_validation_errors(exc: ValidationError) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for item in exc.errors(include_url=False):
        safe_item = dict(item)
        if "ctx" in safe_item and isinstance(safe_item["ctx"], dict):
            safe_item["ctx"] = {k: str(v) for k, v in safe_item["ctx"].items()}
        normalized.append(safe_item)
    return normalized


@router.post("/events", dependencies=[Depends(require_api_key)])
async def ingest_events(
    body: Any = Body(...),
    event_logger: EventLoggerService = Depends(get_event_logger),
) -> dict[str, Any]:
    if isinstance(body, dict) and isinstance(body.get("events"), list):
        raw_events = body["events"]
    elif isinstance(body, list):
        raw_events = body
    elif isinstance(body, dict):
        raw_events = [body]
    else:
        return {
            "accepted": 0,
            "rejected": 1,
            "errors": [{"index": 0, "error": "Body must be an object or an events list"}],
        }

    accepted = 0
    rejected = 0
    errors: list[dict[str, Any]] = []

    for index, raw_event in enumerate(raw_events):
        try:
            event = EventEnvelope.model_validate(raw_event)
        except ValidationError as exc:
            rejected += 1
            errors.append(
                {
                    "index": index,
                    "error": "validation_failed",
                    "details": normalize_validation_errors(exc),
                }
            )
            continue

        try:
            await event_logger.emit_event(event)
            accepted += 1
        except StorageUploadError as exc:
            rejected += 1
            errors.append(
                {
                    "index": index,
                    "error": "storage_upload_failed",
                    "details": str(exc),
                }
            )

    return {
        "accepted": accepted,
        "rejected": rejected,
        "errors": errors,
    }


@router.get("/metrics/basic")
async def metrics_basic(
    metrics: MetricsService = Depends(get_metrics),
) -> dict[str, Any]:
    return await metrics.snapshot()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
