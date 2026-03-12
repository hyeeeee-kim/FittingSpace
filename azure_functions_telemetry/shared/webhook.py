from __future__ import annotations

import json
import urllib.request
from typing import Any


class WebhookNotifier:
    def __init__(self, webhook_url: str) -> None:
        self._webhook_url = str(webhook_url or "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self._webhook_url)

    def send(self, payload: dict[str, Any]) -> bool:
        if not self.is_configured:
            return False
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self._webhook_url,
            data=body,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return 200 <= int(getattr(response, "status", 0) or 0) < 300
