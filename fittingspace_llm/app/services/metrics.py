from __future__ import annotations

import asyncio
from collections import deque
from typing import Any

from app.schemas.events import ALLOWED_EVENT_PREFIXES, EventEnvelope, event_domain


class MetricsService:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._total_events = 0
        self._by_domain = {domain: 0 for domain in ALLOWED_EVENT_PREFIXES}
        self._last_events: deque[dict[str, Any]] = deque(maxlen=10)
        self._total_chat_requests = 0
        self._last_chat_trace_id: str | None = None

    async def record_event(self, event: EventEnvelope) -> None:
        domain = event_domain(event.event_name)

        async with self._lock:
            self._total_events += 1
            if domain not in self._by_domain:
                self._by_domain[domain] = 0
            self._by_domain[domain] += 1
            self._last_events.append(
                {
                    "event_name": event.event_name,
                    "received_at": event.received_at.isoformat(),
                    "trace_id": str(event.trace_id),
                }
            )

    async def record_chat_request(self, trace_id: str) -> None:
        async with self._lock:
            self._total_chat_requests += 1
            self._last_chat_trace_id = str(trace_id)

    async def snapshot(self) -> dict[str, Any]:
        async with self._lock:
            return {
                "total_events": self._total_events,
                "by_domain": dict(self._by_domain),
                "last_10_events": list(self._last_events),
                "total_chat_requests": self._total_chat_requests,
                "last_chat_trace_id": self._last_chat_trace_id,
            }
