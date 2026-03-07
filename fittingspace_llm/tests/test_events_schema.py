from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.events import EventEnvelope, sanitize_event_name_for_blob


def build_event(event_name: str = "fs.chat.user_message_sent") -> dict:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "event_id": str(uuid4()),
        "event_name": event_name,
        "event_version": 1,
        "occurred_at": now,
        "received_at": now,
        "trace_id": str(uuid4()),
        "request_id": "req-123",
        "payload": {"message_length": 12, "intent": "poc"},
    }


def test_event_envelope_validates() -> None:
    event = EventEnvelope.model_validate(build_event())
    assert event.event_name == "fs.chat.user_message_sent"
    assert event.platform == "web"
    assert event.locale == "ko-KR"


def test_event_name_prefix_rejected() -> None:
    with pytest.raises(ValidationError):
        EventEnvelope.model_validate(build_event(event_name="invalid.event"))


def test_sanitize_event_name_for_blob_ascii_only() -> None:
    sanitized = sanitize_event_name_for_blob("fs.chat.메시지_sent!@#")
    assert "." not in sanitized
    assert all(ch.isascii() for ch in sanitized)
