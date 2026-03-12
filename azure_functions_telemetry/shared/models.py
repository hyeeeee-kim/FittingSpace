from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_EVENT_PREFIXES = ("fs.shop", "fs.fit", "fs.ai", "fs.chat", "fs.dx")
ALLOWED_HTTP_EVENT_NAMES = frozenset(
    {
        "fs.shop.page_viewed",
        "fs.shop.product_viewed",
        "fs.shop.recommendation_clicked",
        "fs.fit.style_upload_requested",
        "fs.fit.style_upload_completed",
        "fs.fit.tryon_started",
        "fs.fit.tryon_completed",
        "fs.fit.tryon_failed",
        "fs.dx.realtime_session_started",
        "fs.dx.realtime_frame_processed",
        "fs.dx.realtime_session_stopped",
    }
)

_NON_ASCII = re.compile(r"[^\x20-\x7E]")


class PIILevel(str, Enum):
    L0 = "L0"
    L1 = "L1"
    L2 = "L2"


class Language(str, Enum):
    ko = "ko"
    en = "en"
    unknown = "unknown"


class Privacy(BaseModel):
    opt_in: bool = True
    pii_level: PIILevel = PIILevel.L1


class CanonicalEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    event_name: str
    event_version: int = 1
    occurred_at: datetime
    received_at: datetime
    trace_id: UUID
    request_id: str

    user_id: str | None = None
    anonymous_id: str | None = None
    session_id: str | None = None

    platform: str = "web"
    app_version: str | None = None
    locale: str = "ko-KR"
    language: Language | None = None

    privacy: Privacy = Field(default_factory=Privacy)
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("event_name")
    @classmethod
    def validate_event_name_prefix(cls, value: str) -> str:
        if not value:
            raise ValueError("event_name cannot be empty")
        if not any(value == prefix or value.startswith(f"{prefix}.") for prefix in ALLOWED_EVENT_PREFIXES):
            raise ValueError(
                "event_name must start with one of: " + ", ".join(ALLOWED_EVENT_PREFIXES)
            )
        return value

    @field_validator("request_id")
    @classmethod
    def validate_request_id(cls, value: str) -> str:
        cleaned = str(value or "").strip()
        if not cleaned:
            raise ValueError("request_id cannot be blank")
        return cleaned

    @field_validator("occurred_at", "received_at", mode="before")
    @classmethod
    def ensure_timezone(cls, value: datetime | str) -> datetime:
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class CollectUiEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_name: str
    occurred_at: datetime
    session_id: str
    payload: dict[str, Any]

    request_id: str | None = None
    trace_id: UUID | None = None
    user_id: str | None = None
    anonymous_id: str | None = None
    locale: str | None = None
    language: Language | None = None
    page: str | None = None
    selected_product_code: str | None = None
    app_version: str | None = None
    platform: str | None = None

    @field_validator("event_name")
    @classmethod
    def validate_ui_event_name(cls, value: str) -> str:
        cleaned = str(value or "").strip()
        if cleaned not in ALLOWED_HTTP_EVENT_NAMES:
            raise ValueError(
                "event_name must be one of: " + ", ".join(sorted(ALLOWED_HTTP_EVENT_NAMES))
            )
        return cleaned

    @field_validator("session_id")
    @classmethod
    def validate_session_id(cls, value: str) -> str:
        cleaned = str(value or "").strip()
        if not cleaned:
            raise ValueError("session_id is required")
        return cleaned

    @field_validator("occurred_at", mode="before")
    @classmethod
    def validate_occurred_at(cls, value: datetime | str) -> datetime:
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def to_canonical_event(
        self,
        *,
        default_locale: str,
    ) -> CanonicalEvent:
        received_at = datetime.now(timezone.utc)
        payload = dict(self.payload or {})
        if self.page:
            payload["page"] = self.page
        if self.selected_product_code:
            payload["selected_product_code"] = self.selected_product_code
        return CanonicalEvent(
            event_id=uuid4(),
            event_name=self.event_name,
            event_version=1,
            occurred_at=self.occurred_at,
            received_at=received_at,
            trace_id=self.trace_id or uuid4(),
            request_id=str(self.request_id or uuid4().hex),
            user_id=self.user_id,
            anonymous_id=self.anonymous_id,
            session_id=self.session_id,
            platform=str(self.platform or "web").strip() or "web",
            app_version=self.app_version,
            locale=str(self.locale or default_locale).strip() or default_locale,
            language=self.language,
            payload=payload,
        )


@dataclass(frozen=True)
class BlobAssetRecord:
    asset_key: str
    asset_type: str
    container_name: str
    blob_name: str
    content_type: str
    byte_size: int
    width: int | None
    height: int | None
    created_at_utc: datetime
    request_id: str | None
    trace_id: str | None
    session_id: str | None
    metadata_json: str


@dataclass(frozen=True)
class StreamMetricRow:
    window_end_utc: datetime
    event_domain: str
    request_count: int
    error_count: int
    error_rate: float
    avg_latency_ms: float | None
    avg_style_score: float | None
    style_upload_count: int
    tryon_completed_count: int
    recommendation_click_count: int


@dataclass(frozen=True)
class OpsAlertRecord:
    alert_id: str
    alert_type: str
    window_end_utc: datetime
    severity: str
    message: str
    sent_at_utc: datetime | None
    status: str


def event_domain(event_name: str) -> str:
    parts = str(event_name or "").split(".")
    if len(parts) >= 2:
        return f"{parts[0]}.{parts[1]}"
    return str(event_name or "")


def sanitize_metadata_value(value: str | None) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        return ""
    return _NON_ASCII.sub("", cleaned)[:512]
