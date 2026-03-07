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
from app.schemas.style import StyleEvaluationPayload, StyleRecommendation, style_payload_reply_length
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
    "당신은 FittingSpace 패션 스타일리스트 AI입니다. "
    "이미지를 바탕으로 스타일을 평가하고 개선 팁을 제시하세요. "
    "반드시 JSON만 반환하고, 마크다운이나 설명 문장은 추가하지 마세요. "
    "JSON 스키마는 다음과 같습니다: "
    '{"style_score": 0~10 float, "one_line": "한국어 한 문장", '
    '"reasons": ["..."], "tips": ["..."], '
    '"recommendations": [{"item":"...", "why":"..."}], '
    '"confidence": 0~1 float (optional)}. '
    "점수는 소수점 한 자리까지 사용하고 과도하게 낙관적이지 않게 평가하세요."
)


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
            + " 사용자 입력이 한국어이므로 기본 응답도 한국어로 작성하세요. "
            + "사용자가 명시적으로 다른 언어를 요청한 경우에만 해당 언어를 사용하세요."
        )
    return _STYLE_SYSTEM_PROMPT_BASE


def _normalize_style_payload_text(payload: StyleEvaluationPayload) -> StyleEvaluationPayload:
    normalized = payload.model_dump()
    normalized["one_line"] = maybe_fix_korean_mojibake(normalized["one_line"])
    normalized["reasons"] = [maybe_fix_korean_mojibake(item) for item in normalized["reasons"]]
    normalized["tips"] = [maybe_fix_korean_mojibake(item) for item in normalized["tips"]]

    recommendations: list[dict[str, str]] = []
    for item in normalized["recommendations"]:
        recommendations.append(
            {
                "item": maybe_fix_korean_mojibake(item["item"]),
                "why": maybe_fix_korean_mojibake(item["why"]),
            }
        )
    normalized["recommendations"] = recommendations
    return StyleEvaluationPayload.model_validate(normalized)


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
                        image_urls=image_urls,
                        context=context,
                    )
                raise

        return await self._generate_mock_style_evaluation(
            message=message,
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
        image_urls: dict[str, str],
        context: dict[str, str],
    ) -> StyleGenerationResult:
        await asyncio.sleep(0.15)

        image_count = len(image_urls)
        score = 7.1 + max(0, image_count - 1) * 0.45
        occasion = context.get("occasion", "").lower()
        season = context.get("season", "").lower()
        if occasion == "office":
            score += 0.2
        elif occasion == "date":
            score += 0.3
        if season in {"fall", "winter"}:
            score += 0.1
        score = round(min(10.0, max(0.0, score)), 1)

        payload = StyleEvaluationPayload(
            style_score=score,
            one_line="전체 조합이 안정적이며 색 균형이 좋아서 실사용하기 좋은 스타일입니다.",
            reasons=[
                "실루엣이 과하지 않아 데일리 착장으로 활용하기 쉽습니다.",
                "아이템 간 톤 차이가 커서 포인트가 자연스럽게 생깁니다.",
            ],
            tips=[
                "신발 또는 가방에 동일 계열 포인트 컬러를 추가해 통일감을 높여보세요.",
                "상하의 소재 대비를 조금 더 주면 체형 보정 효과가 좋아집니다.",
            ],
            recommendations=[
                StyleRecommendation(
                    item="미니멀 가죽 벨트",
                    why="허리 라인을 정리해 전체 비율을 더 또렷하게 만들어줍니다.",
                ),
                StyleRecommendation(
                    item="톤온톤 아우터",
                    why="현재 팔레트를 유지하면서 계절감과 완성도를 동시에 높일 수 있습니다.",
                ),
            ],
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
                    "사용자 요청을 바탕으로 스타일을 평가해주세요. "
                    f"message={message}\n"
                    f"context={context_text}\n"
                    "반드시 지정된 JSON 스키마로만 응답하세요."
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
