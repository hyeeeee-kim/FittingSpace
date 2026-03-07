from __future__ import annotations

import re
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_EVENT_PREFIXES = ("fs.shop", "fs.fit", "fs.ai", "fs.chat", "fs.dx")
_ALLOWED_BLOB_EVENT_CHARS = re.compile(r"[^A-Za-z0-9_-]")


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


class EventEnvelope(BaseModel):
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

        is_allowed = any(value == p or value.startswith(f"{p}.") for p in ALLOWED_EVENT_PREFIXES)
        if not is_allowed:
            raise ValueError(
                "event_name must start with one of: " + ", ".join(ALLOWED_EVENT_PREFIXES)
            )
        return value

    @field_validator("event_version")
    @classmethod
    def validate_event_version(cls, value: int) -> int:
        if value < 1:
            raise ValueError("event_version must be >= 1")
        return value

    @field_validator("request_id")
    @classmethod
    def validate_request_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("request_id cannot be blank")
        return cleaned

    @field_validator("occurred_at", "received_at", mode="before")
    @classmethod
    def ensure_timezone(cls, value: datetime) -> datetime:
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


def event_domain(event_name: str) -> str:
    parts = event_name.split(".")
    if len(parts) >= 2:
        return f"{parts[0]}.{parts[1]}"
    return event_name


def sanitize_event_name_for_blob(event_name: str, max_length: int = 80) -> str:
    sanitized = event_name.replace(".", "-")
    sanitized = _ALLOWED_BLOB_EVENT_CHARS.sub("-", sanitized)
    sanitized = re.sub(r"-+", "-", sanitized).strip("-")

    if not sanitized:
        sanitized = "event"

    return sanitized[:max_length]
