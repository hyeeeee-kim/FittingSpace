from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

import httpx

from mvp_api.settings import Settings


@dataclass
class TelemetryServiceError(Exception):
    code: str
    message: str
    status_code: int = 502
    retryable: bool = False

    def __str__(self) -> str:
        return self.message


class TelemetryGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.collect_url = str(settings.telemetry_collect_url or "").strip()
        self.api_key = str(settings.telemetry_api_key or "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.collect_url)

    def collect_event(
        self,
        *,
        event_name: str,
        session_id: str,
        payload: dict[str, Any],
        occurred_at: datetime | None = None,
        request_id: str | None = None,
        trace_id: str | None = None,
        user_id: str | None = None,
        anonymous_id: str | None = None,
        locale: str | None = None,
        language: str | None = None,
        page: str | None = None,
        selected_product_code: str | None = None,
        app_version: str | None = None,
    ) -> dict[str, Any]:
        if not self.is_configured:
            return {"status": "skipped", "reason": "telemetry_not_configured"}

        normalized_trace_id = self._normalize_uuid(trace_id) or str(uuid4())
        body: dict[str, Any] = {
            "event_name": str(event_name or "").strip(),
            "occurred_at": (occurred_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "session_id": str(session_id or "").strip(),
            "payload": payload if isinstance(payload, dict) else {},
            "request_id": str(request_id or uuid4().hex),
            "trace_id": normalized_trace_id,
        }
        optional_fields = {
            "user_id": user_id,
            "anonymous_id": anonymous_id,
            "locale": locale,
            "language": language,
            "page": page,
            "selected_product_code": selected_product_code,
            "app_version": app_version,
        }
        for key, value in optional_fields.items():
            cleaned = str(value or "").strip()
            if cleaned:
                body[key] = cleaned

        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key

        try:
            with httpx.Client(timeout=float(max(1, self.settings.telemetry_timeout_sec))) as client:
                response = client.post(self.collect_url, json=body, headers=headers)
        except httpx.TimeoutException as exc:
            raise TelemetryServiceError(
                code="telemetry_timeout",
                message=f"telemetry request timed out: {exc}",
                status_code=504,
                retryable=True,
            ) from exc
        except httpx.RequestError as exc:
            raise TelemetryServiceError(
                code="telemetry_unreachable",
                message=f"telemetry request failed: {exc}",
                status_code=502,
                retryable=True,
            ) from exc

        response_body = self._safe_json(response)
        if response.status_code >= 400:
            detail = self._extract_error_message(response_body) or f"telemetry request failed: HTTP {response.status_code}"
            raise TelemetryServiceError(
                code=f"telemetry_http_{response.status_code}",
                message=detail,
                status_code=response.status_code,
                retryable=response.status_code >= 500,
            )
        return response_body if isinstance(response_body, dict) else {"status": "accepted"}

    @staticmethod
    def _safe_json(response: httpx.Response) -> Any:
        try:
            return response.json()
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _extract_error_message(payload: Any) -> str:
        if isinstance(payload, dict):
            for key in ("detail", "message", "error", "status"):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
        return ""

    @staticmethod
    def _normalize_uuid(value: str | None) -> str | None:
        raw = str(value or "").strip()
        if not raw:
            return None
        try:
            return str(UUID(raw))
        except Exception:
            return None
