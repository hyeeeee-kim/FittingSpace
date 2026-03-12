from __future__ import annotations

import asyncio
import json
import math
import random
import re
import time
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.core.config import Settings
from app.schemas.events import Language
from app.schemas.style import (
    StyleEvaluationPayload,
    StyleMinimalChange,
    StyleTpoGroups,
    TpoLabelReason,
    style_payload_reply_length,
)
from app.services.text_fix import maybe_fix_korean_mojibake

_MOCK_MODEL_NAME = "mock-v1"
_MOCK_REPLY_KO = (
    "\uc548\ub155\ud558\uc138\uc694. "
    "FittingSpace PoC\uc6a9 \ubaa8\uc758 \uc751\ub2f5\uc785\ub2c8\ub2e4."
)
_MOCK_REPLY_EN = "Hello. This is a mock response for the FittingSpace PoC."
_MOCK_REPLY_UNKNOWN = "Hi. This is a mock response for the FittingSpace PoC."
_STYLE_IMAGE_ORDER = ("user_outfit", "product", "tryon")
_STYLE_IMAGE_LABELS = {
    "user_outfit": "user_outfit",
    "product": "product",
    "tryon": "tryon",
}
_STYLE_SYSTEM_PROMPT_BASE = (
    "You are FitMate's style and TPO reviewer. "
    "Analyze the user's look from the image and return JSON only. "
    "Do not return markdown or prose outside JSON. "
    "Use these fixed TPO labels only: daily, date, festival, formal, office, vacation. "
    "Use these minimal_change.action values only: replace_upper, replace_bottom, replace_with_overall. "
    "Return JSON in this schema: "
    '{"style_score": 0~10 float, '
    '"one_line": "short summary", '
    '"strengths": ["..."], '
    '"cautions": ["..."], '
    '"tpo": {"primary":[{"label":"office","reason":"..."}], "secondary":[...], "avoid":[...]}, '
    '"minimal_change": {"action":"replace_upper|replace_bottom|replace_with_overall", "reason":"...", "expected_effect":"..."}, '
    '"confidence": 0~1 float (optional)}.'
)
_STYLE_TPO_LABELS = ("daily", "date", "festival", "formal", "office", "vacation")


class LLMProviderError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class LLMGenerationResult:
    reply: str
    provider: str
    model_or_deployment: str
    latency_ms: int
    tokens_in: int
    tokens_out: int


@dataclass(frozen=True, slots=True)
class StyleGenerationResult:
    payload: StyleEvaluationPayload
    provider: str
    model_or_deployment: str
    latency_ms: int
    tokens_in: int
    tokens_out: int
    reply_length: int


def _estimate_tokens(char_count: int) -> int:
    return max(1, math.ceil(char_count / 4))


def _system_prompt(language: Language) -> str:
    if language == Language.ko:
        return (
            "You are a FittingSpace assistant. The user message is in Korean. "
            "Respond in Korean by default unless the user explicitly asks for another language. "
            "Be concise and helpful."
        )
    if language == Language.en:
        return "You are a FittingSpace assistant. Reply in English, concise and helpful."
    return "You are a FittingSpace assistant. Reply concisely and helpfully."


def _style_system_prompt(language: Language) -> str:
    if language == Language.ko:
        return (
            _STYLE_SYSTEM_PROMPT_BASE
            + " The user language is Korean. Write one_line, strengths, cautions, reasons, and minimal_change.reason in Korean."
        )
    return _STYLE_SYSTEM_PROMPT_BASE


def _normalize_style_payload_text(payload: StyleEvaluationPayload) -> StyleEvaluationPayload:
    normalized = payload.model_dump()
    normalized["one_line"] = maybe_fix_korean_mojibake(normalized["one_line"])
    normalized["strengths"] = [maybe_fix_korean_mojibake(item) for item in normalized["strengths"]]
    normalized["cautions"] = [maybe_fix_korean_mojibake(item) for item in normalized["cautions"]]

    tpo_payload = normalized.get("tpo") if isinstance(normalized.get("tpo"), dict) else {}
    for bucket_name in ("primary", "secondary", "avoid"):
        bucket = tpo_payload.get(bucket_name)
        if not isinstance(bucket, list):
            continue
        tpo_payload[bucket_name] = [
            {
                "label": item.get("label"),
                "reason": maybe_fix_korean_mojibake(str(item.get("reason") or "").strip()),
            }
            for item in bucket
            if isinstance(item, dict)
        ]
    normalized["tpo"] = tpo_payload

    minimal_change = normalized.get("minimal_change") if isinstance(normalized.get("minimal_change"), dict) else {}
    for key in ("reason", "expected_effect"):
        minimal_change[key] = maybe_fix_korean_mojibake(str(minimal_change.get(key) or "").strip())
    normalized["minimal_change"] = minimal_change
    return StyleEvaluationPayload.model_validate(normalized)


def _pick_primary_tpo(occasion: str) -> str:
    normalized = str(occasion or "").strip().lower()
    if normalized in _STYLE_TPO_LABELS:
        return normalized
    return "daily"


def _pick_secondary_tpo(primary: str) -> str:
    if primary == "office":
        return "formal"
    if primary == "vacation":
        return "daily"
    if primary == "festival":
        return "date"
    return "date" if primary != "date" else "daily"


def _pick_minimal_change_action(category: str) -> str:
    normalized = str(category or "").strip().lower()
    if normalized == "upper":
        return "replace_bottom"
    if normalized == "bottom":
        return "replace_upper"
    if normalized == "overall":
        return "replace_with_overall"
    return "replace_upper"


class LLMClientService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._azure_client: Any = None

    def configured_target(self) -> tuple[str, str]:
        if self._settings.model_provider == "azure_openai":
            deployment = self._settings.azure_openai_deployment or "unknown-deployment"
            return "azure_openai", deployment
        return "mock", _MOCK_MODEL_NAME

    async def generate_reply(self, *, message: str, language: Language) -> LLMGenerationResult:
        if self._settings.model_provider == "azure_openai":
            try:
                return await self._generate_azure_openai_reply(message=message, language=language)
            except LLMProviderError:
                if self._settings.fallback_to_mock:
                    return await self._generate_mock_reply(message=message, language=language)
                raise

        return await self._generate_mock_reply(message=message, language=language)

    async def generate_style_evaluation(
        self,
        *,
        message: str,
        language: Language,
        image_urls: dict[str, str],
        context: dict[str, str],
    ) -> StyleGenerationResult:
        if self._settings.model_provider == "azure_openai":
            try:
                return await self._generate_azure_style_evaluation(
                    message=message,
                    language=language,
                    image_urls=image_urls,
                    context=context,
                )
            except LLMProviderError:
                if self._settings.fallback_to_mock:
                    return await self._generate_mock_style_evaluation(
                        message=message,
                        language=language,
                        image_urls=image_urls,
                        context=context,
                    )
                raise

        return await self._generate_mock_style_evaluation(
            message=message,
            language=language,
            image_urls=image_urls,
            context=context,
        )

    async def _generate_mock_reply(self, *, message: str, language: Language) -> LLMGenerationResult:
        latency_ms = random.randint(300, 900)
        await asyncio.sleep(latency_ms / 1000)

        if language == Language.ko:
            reply = _MOCK_REPLY_KO
        elif language == Language.en:
            reply = _MOCK_REPLY_EN
        else:
            reply = _MOCK_REPLY_UNKNOWN

        reply = maybe_fix_korean_mojibake(reply)

        return LLMGenerationResult(
            reply=reply,
            provider="mock",
            model_or_deployment=_MOCK_MODEL_NAME,
            latency_ms=latency_ms,
            tokens_in=_estimate_tokens(len(message)),
            tokens_out=_estimate_tokens(len(reply)),
        )

    async def _generate_mock_style_evaluation(
        self,
        *,
        message: str,
        language: Language,
        image_urls: dict[str, str],
        context: dict[str, str],
    ) -> StyleGenerationResult:
        await asyncio.sleep(0.15)

        image_count = len(image_urls)
        score = 7.1 + max(0, image_count - 1) * 0.45
        primary_label = _pick_primary_tpo(context.get("occasion", ""))
        secondary_label = _pick_secondary_tpo(primary_label)
        if primary_label == "office":
            score += 0.2
        elif primary_label == "date":
            score += 0.3
        if context.get("season", "").lower() in {"fall", "winter", "\uac00\uc744", "\uaca8\uc6b8"}:
            score += 0.1
        score = round(min(10.0, max(0.0, score)), 1)

        if language == Language.ko:
            payload = StyleEvaluationPayload(
                style_score=score,
                one_line="일상에서는 안정적이고, 약간의 포인트를 더하면 상황 적합도가 더 또렷해질 룩입니다.",
                strengths=[
                    "실루엣이 깔끔해서 전반적으로 단정하게 보입니다.",
                    "색 조합이 안정적이라 무난하게 활용하기 좋습니다.",
                ],
                cautions=[
                    "격식을 더 요구하는 자리에서는 포인트가 조금 약할 수 있습니다.",
                    "행사성 있는 분위기에는 다소 편안하게 느껴질 수 있습니다.",
                ],
                tpo=StyleTpoGroups(
                    primary=[
                        TpoLabelReason(
                            label=primary_label,
                            reason="전체 스타일이 실용적이고 부담 없이 입기 좋은 방향으로 정리되어 있습니다.",
                        )
                    ],
                    secondary=[
                        TpoLabelReason(
                            label=secondary_label,
                            reason="조금 더 정돈된 연출을 더하면 이 상황에도 자연스럽게 맞출 수 있습니다.",
                        )
                    ],
                    avoid=[
                        TpoLabelReason(
                            label="festival",
                            reason="포인트 요소가 강하지 않아 존재감이 필요한 자리에는 다소 약할 수 있습니다.",
                        )
                    ],
                ),
                minimal_change=StyleMinimalChange(
                    action=_pick_minimal_change_action(context.get("category", "")),
                    reason="핵심 아이템 한 가지만 바꿔도 전체 인상을 더 또렷하게 정리할 수 있습니다.",
                    expected_effect="formal_balance" if primary_label in {"office", "formal"} else "styling_focus",
                ),
                confidence=round(min(0.95, 0.72 + (image_count - 1) * 0.08), 2),
            )
        else:
            payload = StyleEvaluationPayload(
                style_score=score,
                one_line="The look is balanced for regular wear and can be sharpened for a clearer occasion fit.",
                strengths=[
                    "The silhouette reads clean and wearable.",
                    "The overall color balance feels stable.",
                ],
                cautions=[
                    "The look needs a stronger focal point for high-formality situations.",
                    "It may feel too relaxed for event-heavy settings.",
                ],
                tpo=StyleTpoGroups(
                    primary=[
                        TpoLabelReason(
                            label=primary_label,
                            reason="The overall styling feels practical and easy to wear in that setting.",
                        )
                    ],
                    secondary=[
                        TpoLabelReason(
                            label=secondary_label,
                            reason="A slightly more polished presentation would still fit this occasion.",
                        )
                    ],
                    avoid=[
                        TpoLabelReason(
                            label="festival",
                            reason="The current styling is not expressive enough for a statement-heavy setting.",
                        )
                    ],
                ),
                minimal_change=StyleMinimalChange(
                    action=_pick_minimal_change_action(context.get("category", "")),
                    reason="Changing one key garment would improve the outfit without rebuilding the full look.",
                    expected_effect="formal_balance" if primary_label in {"office", "formal"} else "styling_focus",
                ),
                confidence=round(min(0.95, 0.72 + (image_count - 1) * 0.08), 2),
            )
        payload = _normalize_style_payload_text(payload)

        return StyleGenerationResult(
            payload=payload,
            provider="mock",
            model_or_deployment=_MOCK_MODEL_NAME,
            latency_ms=150,
            tokens_in=_estimate_tokens(len(message) + 120 * image_count),
            tokens_out=_estimate_tokens(len(payload.model_dump_json())),
            reply_length=style_payload_reply_length(payload),
        )

    async def _generate_azure_openai_reply(
        self,
        *,
        message: str,
        language: Language,
    ) -> LLMGenerationResult:
        started_at = time.perf_counter()
        response = await asyncio.to_thread(
            self._call_azure_openai_sync,
            message,
            _system_prompt(language),
        )

        reply = self._extract_reply_text(response)
        if not reply:
            raise LLMProviderError("Azure OpenAI returned an empty reply")
        reply = maybe_fix_korean_mojibake(reply)

        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None)
        completion_tokens = getattr(usage, "completion_tokens", None)

        tokens_in = (
            int(prompt_tokens)
            if isinstance(prompt_tokens, int) and prompt_tokens > 0
            else _estimate_tokens(len(message))
        )
        tokens_out = (
            int(completion_tokens)
            if isinstance(completion_tokens, int) and completion_tokens > 0
            else _estimate_tokens(len(reply))
        )

        return LLMGenerationResult(
            reply=reply,
            provider="azure_openai",
            model_or_deployment=self._settings.azure_openai_deployment or "unknown-deployment",
            latency_ms=int((time.perf_counter() - started_at) * 1000),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )

    async def _generate_azure_style_evaluation(
        self,
        *,
        message: str,
        language: Language,
        image_urls: dict[str, str],
        context: dict[str, str],
    ) -> StyleGenerationResult:
        started_at = time.perf_counter()
        response = await asyncio.to_thread(
            self._call_azure_style_sync,
            message,
            language,
            image_urls,
            context,
        )

        raw_content = self._extract_reply_text(response)
        if not raw_content:
            raise LLMProviderError("Azure OpenAI returned an empty style response")

        payload = self._parse_style_payload(raw_content)
        payload = _normalize_style_payload_text(payload)

        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None)
        completion_tokens = getattr(usage, "completion_tokens", None)

        tokens_in = (
            int(prompt_tokens)
            if isinstance(prompt_tokens, int) and prompt_tokens > 0
            else _estimate_tokens(len(message) + (200 * len(image_urls)))
        )
        tokens_out = (
            int(completion_tokens)
            if isinstance(completion_tokens, int) and completion_tokens > 0
            else _estimate_tokens(len(raw_content))
        )

        return StyleGenerationResult(
            payload=payload,
            provider="azure_openai",
            model_or_deployment=self._settings.azure_openai_deployment or "unknown-deployment",
            latency_ms=int((time.perf_counter() - started_at) * 1000),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            reply_length=len(raw_content),
        )

    def _call_azure_openai_sync(self, message: str, system_prompt: str) -> Any:
        if not self._settings.azure_openai_deployment:
            raise LLMProviderError("AZURE_OPENAI_DEPLOYMENT is not configured")

        client = self._get_azure_client()
        try:
            return client.chat.completions.create(
                model=self._settings.azure_openai_deployment,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": message},
                ],
            )
        except Exception as exc:
            raise LLMProviderError("Azure OpenAI request failed") from exc

    def _call_azure_style_sync(
        self,
        message: str,
        language: Language,
        image_urls: dict[str, str],
        context: dict[str, str],
    ) -> Any:
        if not self._settings.azure_openai_deployment:
            raise LLMProviderError("AZURE_OPENAI_DEPLOYMENT is not configured")

        client = self._get_azure_client()
        user_content = self._build_style_user_content(message=message, image_urls=image_urls, context=context)

        try:
            return client.chat.completions.create(
                model=self._settings.azure_openai_deployment,
                messages=[
                    {"role": "system", "content": _style_system_prompt(language)},
                    {"role": "user", "content": user_content},
                ],
                temperature=0.2,
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            raise LLMProviderError("Azure OpenAI style request failed") from exc

    @staticmethod
    def _build_style_user_content(
        *,
        message: str,
        image_urls: dict[str, str],
        context: dict[str, str],
    ) -> list[dict[str, Any]]:
        context_parts = [f"{k}={v}" for k, v in context.items() if isinstance(v, str) and v.strip()]
        context_text = ", ".join(context_parts) if context_parts else "none"

        content: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    "Review the outfit image for TPO suitability and minimal-change improvement.\n"
                    f"message={message}\n"
                    f"context={context_text}\n"
                    "Return JSON in the requested schema only."
                ),
            }
        ]

        for image_type in _STYLE_IMAGE_ORDER:
            url = image_urls.get(image_type)
            if not url:
                continue
            content.append({"type": "text", "text": f"[{_STYLE_IMAGE_LABELS[image_type]}]"})
            content.append({"type": "image_url", "image_url": {"url": url}})

        return content

    @staticmethod
    def _parse_style_payload(raw_content: str) -> StyleEvaluationPayload:
        cleaned = raw_content.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r"\s*```$", "", cleaned)
            cleaned = cleaned.strip()

        try:
            decoded = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise LLMProviderError("style evaluation JSON parsing failed") from exc

        try:
            return StyleEvaluationPayload.model_validate(decoded)
        except ValidationError as exc:
            raise LLMProviderError("style evaluation schema validation failed") from exc

    def _get_azure_client(self) -> Any:
        if self._azure_client is None:
            self._azure_client = self._build_azure_client()
        return self._azure_client

    def _build_azure_client(self) -> Any:
        if not self._settings.azure_openai_endpoint or not self._settings.azure_openai_api_key:
            raise LLMProviderError("Azure OpenAI endpoint or API key is not configured")

        try:
            from openai import AzureOpenAI
        except ImportError as exc:
            raise LLMProviderError("openai package is not installed") from exc

        return AzureOpenAI(
            azure_endpoint=self._settings.azure_openai_endpoint,
            api_key=self._settings.azure_openai_api_key,
            api_version=self._settings.azure_openai_api_version,
            timeout=self._settings.azure_openai_timeout_seconds,
        )

    @staticmethod
    def _extract_reply_text(response: Any) -> str:
        choices = getattr(response, "choices", None) or []
        if not choices:
            return ""

        message = getattr(choices[0], "message", None)
        content = getattr(message, "content", "")
        if isinstance(content, str):
            return content.strip()

        if isinstance(content, list):
            parts: list[str] = []
            for part in content:
                text_value = getattr(part, "text", None)
                if isinstance(text_value, str) and text_value.strip():
                    parts.append(text_value.strip())
                    continue

                if isinstance(part, dict):
                    dict_text = part.get("text")
                    if isinstance(dict_text, str) and dict_text.strip():
                        parts.append(dict_text.strip())

            return " ".join(parts).strip()

        return ""
