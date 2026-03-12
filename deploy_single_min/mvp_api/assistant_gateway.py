from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx

from mvp_api.settings import Settings


@dataclass
class AssistantServiceError(Exception):
    code: str
    message: str
    status_code: int = 502
    retryable: bool = False
    upstream_status: int | None = None

    def __str__(self) -> str:
        return self.message


class AssistantGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = str(settings.assistant_internal_base_url or "").strip().rstrip("/")
        self.api_key = str(settings.assistant_internal_api_key or "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url)

    def health(self) -> dict[str, Any]:
        return self._request_json("GET", "/health", timeout_sec=self.settings.assistant_timeout_health_sec, include_auth=False)

    def chat(self, *, message: str, session_id: str, user_id: str = "anonymous") -> dict[str, Any]:
        payload = {
            "message": str(message or "").strip(),
            "session_id": str(session_id or "").strip(),
            "user_id": str(user_id or "anonymous").strip() or "anonymous",
        }
        return self._request_json("POST", "/chat", payload=payload, timeout_sec=self.settings.assistant_timeout_chat_sec)

    def recommend(
        self,
        *,
        query: str,
        mode: str,
        top_k: int,
        filters: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "query": str(query or "").strip(),
            "mode": str(mode or "single").strip() or "single",
            "top_k": int(top_k),
        }
        cleaned_filters = {
            str(key).strip(): str(value).strip()
            for key, value in (filters or {}).items()
            if str(key).strip() and str(value).strip()
        }
        if cleaned_filters:
            payload["filters"] = cleaned_filters
        return self._request_json("POST", "/recommend", payload=payload, timeout_sec=self.settings.assistant_timeout_recommend_sec)

    def orchestrate(
        self,
        *,
        message: str,
        top_k: int,
        mode: str | None = None,
        context: dict[str, str] | None = None,
        images: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "message": str(message or "").strip(),
            "top_k": int(top_k),
            "context": {
                str(key).strip(): str(value).strip()
                for key, value in (context or {}).items()
                if str(key).strip() and str(value).strip()
            },
        }
        clean_mode = str(mode or "").strip().lower()
        if clean_mode:
            payload["mode"] = clean_mode
        clean_images = {
            str(key).strip(): str(value).strip()
            for key, value in (images or {}).items()
            if str(key).strip() and str(value).strip()
        }
        if clean_images:
            payload["images"] = clean_images
        return self._request_json("POST", "/chat/orchestrate", payload=payload, timeout_sec=self.settings.assistant_timeout_orchestrate_sec)

    def style(
        self,
        *,
        message: str,
        session_id: str,
        images: dict[str, str],
        context: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        clean_images = {
            str(key).strip(): str(value).strip()
            for key, value in (images or {}).items()
            if str(key).strip() and str(value).strip()
        }
        if not clean_images:
            raise AssistantServiceError(
                code="assistant_style_images_missing",
                message="style request requires at least one image URL",
                status_code=400,
                retryable=False,
            )

        payload: dict[str, Any] = {
            "message": str(message or "").strip(),
            "images": clean_images,
            "context": {
                str(key).strip(): str(value).strip()
                for key, value in (context or {}).items()
                if str(key).strip() and str(value).strip()
            },
        }
        normalized_session_id = self._normalize_uuid(session_id)
        if normalized_session_id:
            payload["session_id"] = normalized_session_id
        return self._request_json("POST", "/chat/style", payload=payload, timeout_sec=self.settings.assistant_timeout_style_sec)

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        timeout_sec: int,
        include_auth: bool = True,
    ) -> dict[str, Any]:
        if not self.is_configured:
            raise AssistantServiceError(
                code="assistant_not_configured",
                message="assistant service base URL is not configured",
                status_code=503,
                retryable=False,
            )

        headers = {"Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if include_auth and self.api_key:
            headers["X-API-Key"] = self.api_key

        url = f"{self.base_url}{path}"

        try:
            with httpx.Client(timeout=float(max(1, timeout_sec))) as client:
                response = client.request(method.upper(), url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise AssistantServiceError(
                code="assistant_timeout",
                message=f"assistant request timed out: {exc}",
                status_code=504,
                retryable=True,
            ) from exc
        except httpx.RequestError as exc:
            raise AssistantServiceError(
                code="assistant_unreachable",
                message=f"assistant request failed: {exc}",
                status_code=502,
                retryable=True,
            ) from exc

        body = self._safe_json(response)
        if response.status_code >= 400:
            detail = self._extract_error_message(body) or f"assistant request failed: HTTP {response.status_code}"
            raise AssistantServiceError(
                code=f"assistant_http_{response.status_code}",
                message=detail,
                status_code=response.status_code,
                retryable=response.status_code >= 500,
                upstream_status=response.status_code,
            )

        if not isinstance(body, dict):
            raise AssistantServiceError(
                code="assistant_bad_response",
                message="assistant service returned a non-object JSON response",
                status_code=502,
                retryable=True,
            )
        return body

    @staticmethod
    def _safe_json(response: httpx.Response) -> Any:
        try:
            return response.json()
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _extract_error_message(payload: Any) -> str:
        if isinstance(payload, dict):
            for key in ("detail", "message", "error"):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
        return ""

    @staticmethod
    def _normalize_uuid(value: str) -> str | None:
        raw = str(value or "").strip()
        if not raw:
            return None
        try:
            return str(UUID(raw))
        except Exception:
            return None
