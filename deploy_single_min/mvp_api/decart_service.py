from __future__ import annotations

from typing import Any

import httpx

from mvp_api.schemas import DecartClientTokenInfo, DecartSessionInfo
from mvp_api.settings import Settings


class DecartService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def create_realtime_session(
        self,
        *,
        requested: bool,
        enable_override: bool | None,
        model: str,
    ) -> DecartSessionInfo:
        if not requested:
            return DecartSessionInfo(requested=False, enabled=False, mode="off", reason="not_requested", model=model)

        enabled = enable_override if enable_override is not None else self.settings.decart_enabled_default
        if not enabled:
            return DecartSessionInfo(requested=True, enabled=False, mode="off", reason="decart_disabled", model=model)

        if not self.settings.decart_api_key:
            return DecartSessionInfo(requested=True, enabled=False, mode="off", reason="missing_api_key", model=model)

        return DecartSessionInfo(
            requested=True,
            enabled=True,
            mode="error",
            reason="sdk_direct_requires_client_token_endpoint",
            model=model,
        )

    async def create_client_token(
        self,
        *,
        requested: bool,
        enable_override: bool | None,
        model: str,
    ) -> DecartClientTokenInfo:
        if not requested:
            return DecartClientTokenInfo(requested=False, enabled=False, mode="off", reason="not_requested", model=model)

        enabled = enable_override if enable_override is not None else self.settings.decart_enabled_default
        if not enabled:
            return DecartClientTokenInfo(requested=True, enabled=False, mode="off", reason="decart_disabled", model=model)

        if not self.settings.decart_api_key:
            return DecartClientTokenInfo(requested=True, enabled=False, mode="off", reason="missing_api_key", model=model)

        if self.settings.decart_mock_mode:
            return DecartClientTokenInfo(
                requested=True,
                enabled=False,
                mode="off",
                reason="mock_mode_enabled_but_disabled_by_policy",
                model=model,
            )

        url = f"{self.settings.decart_base_url}/v1/client/tokens"
        headers = {"x-api-key": self.settings.decart_api_key}

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(url, headers=headers)
                response.raise_for_status()
                body = response.json()
        except Exception as exc:  # noqa: BLE001
            return DecartClientTokenInfo(
                requested=True,
                enabled=True,
                mode="error",
                reason=f"client_token_request_failed: {exc}",
                model=model,
            )

        token = self._extract_client_token(body)
        if not token:
            return DecartClientTokenInfo(
                requested=True,
                enabled=True,
                mode="error",
                reason="client_token_not_found_in_response",
                raw=self._safe_raw(body),
                model=model,
            )

        expires_at = None
        if isinstance(body, dict):
            for key in ("expiresAt", "expires_at", "expires"):
                value = body.get(key)
                if isinstance(value, str) and value.strip():
                    expires_at = value.strip()
                    break

        return DecartClientTokenInfo(
            requested=True,
            enabled=True,
            mode="on",
            client_token=token,
            expires_at=expires_at,
            model=model,
            raw=self._safe_raw(body),
        )

    @staticmethod
    def _extract_token(body: Any) -> str | None:
        if not isinstance(body, dict):
            return None
        for key in ("session_token", "token", "client_secret", "id_token"):
            value = body.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    @staticmethod
    def _extract_client_token(body: Any) -> str | None:
        if not isinstance(body, dict):
            return None
        for key in ("apiKey", "api_key", "client_token", "token"):
            value = body.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    @staticmethod
    def _safe_raw(body: Any) -> dict[str, Any]:
        if isinstance(body, dict):
            return {k: v for k, v in body.items() if k.lower() not in {"api_key", "authorization"}}
        return {"value": str(body)}
