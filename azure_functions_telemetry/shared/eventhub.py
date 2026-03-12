from __future__ import annotations

import json
import threading

try:
    from azure.eventhub import EventData, EventHubProducerClient
except ImportError:  # pragma: no cover - optional at runtime
    EventData = None
    EventHubProducerClient = None

from .config import TelemetrySettings
from .models import CanonicalEvent


class EventHubPublisher:
    def __init__(self, settings: TelemetrySettings) -> None:
        self._settings = settings
        self._client: EventHubProducerClient | None = None
        self._lock = threading.Lock()

    @property
    def is_configured(self) -> bool:
        return bool(
            self._settings.event_hub_connection_string and self._settings.event_hub_name
        )

    def publish_event(self, event: CanonicalEvent) -> bool:
        if not self.is_configured or EventHubProducerClient is None or EventData is None:
            return False
        payload = json.dumps(event.model_dump(mode="json"), ensure_ascii=False)
        with self._lock:
            if self._client is None:
                self._client = EventHubProducerClient.from_connection_string(
                    conn_str=self._settings.event_hub_connection_string,
                    eventhub_name=self._settings.event_hub_name,
                )
            batch = self._client.create_batch()
            batch.add(EventData(payload))
            self._client.send_batch(batch)
        return True

    def close(self) -> None:
        with self._lock:
            if self._client is not None:
                self._client.close()
                self._client = None
