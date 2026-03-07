from __future__ import annotations

import logging
from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.core.config import Settings
from app.schemas.events import EventEnvelope, Language, Privacy
from app.services.metrics import MetricsService
from app.services.storage_blob import BlobStorageService


class EventLoggerService:
    def __init__(
        self,
        storage_service: BlobStorageService,
        metrics_service: MetricsService,
        settings: Settings,
    ) -> None:
        self._storage_service = storage_service
        self._metrics_service = metrics_service
        self._settings = settings
        self._logger = logging.getLogger("app.event_logger")

    def create_envelope(
        self,
        *,
        event_name: str,
        request_id: str,
        trace_id: UUID,
        payload: dict,
        occurred_at: datetime | None = None,
        user_id: str | None = None,
        anonymous_id: str | None = None,
        session_id: str | None = None,
        platform: str = "web",
        app_version: str | None = None,
        locale: str = "ko-KR",
        language: Language | None = None,
        privacy: Privacy | None = None,
    ) -> EventEnvelope:
        now = datetime.now(timezone.utc)

        return EventEnvelope(
            event_id=uuid4(),
            event_name=event_name,
            event_version=1,
            occurred_at=occurred_at or now,
            received_at=now,
            trace_id=trace_id,
            request_id=request_id,
            user_id=user_id,
            anonymous_id=anonymous_id,
            session_id=session_id,
            platform=platform,
            app_version=app_version,
            locale=locale,
            language=language,
            privacy=privacy or Privacy(),
            payload=payload,
        )

    async def emit_event(self, event: EventEnvelope) -> str:
        blob_name = await self._storage_service.upload_event(event)
        await self._metrics_service.record_event(event)

        self._logger.info(
            "event_uploaded",
            extra={
                "request_id": event.request_id,
                "trace_id": str(event.trace_id),
                "event_name": event.event_name,
                "blob_name": blob_name,
            },
        )
        return blob_name

    async def emit_many(self, events: list[EventEnvelope]) -> list[str]:
        uploaded: list[str] = []
        for event in events:
            uploaded.append(await self.emit_event(event))
        return uploaded
