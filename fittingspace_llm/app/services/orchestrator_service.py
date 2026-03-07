from __future__ import annotations

import re
import time
from typing import Any
from uuid import UUID, uuid4

from app.schemas.events import Language
from app.schemas.orchestrate import (
    OrchestrateContext,
    OrchestrateImages,
    OrchestrateRequest,
    OrchestrateResponse,
    OrchestrateSummary,
)
from app.schemas.recommend import (
    RecommendFilters,
    RecommendOutfitResponse,
    RecommendRequest,
    RecommendSingleResponse,
)
from app.schemas.style import StyleChatResponse, style_payload_response_dict
from app.services.event_logger import EventLoggerService
from app.services.intent_router import ExtractedHints, extract_hints, route_intent
from app.services.llm_client import LLMClientService, LLMProviderError
from app.services.metrics import MetricsService
from app.services.recommendation_service import RecommendationService
from app.services.text_fix import normalize_chat_reply, normalize_style_response

_HANGUL_PATTERN = re.compile(r"[\uAC00-\uD7A3]")
_ASCII_ALPHA_PATTERN = re.compile(r"[A-Za-z]")

_VALID_MODES = {"single", "overall", "outfit"}


class OrchestratorValidationError(ValueError):
    pass


class OrchestratorService:
    def __init__(
        self,
        *,
        llm_client: LLMClientService,
        recommendation_service: RecommendationService,
        event_logger: EventLoggerService,
        metrics: MetricsService,
    ) -> None:
        self._llm_client = llm_client
        self._recommendation_service = recommendation_service
        self._event_logger = event_logger
        self._metrics = metrics

    async def orchestrate(self, body: OrchestrateRequest, *, request_id: str) -> OrchestrateResponse:
        started_at = time.perf_counter()
        trace_id = uuid4()
        session_id = str(uuid4())
        language = self._detect_language(body.message)

        query = body.message.strip()
        if not query:
            raise OrchestratorValidationError("message must not be empty")
        if body.top_k <= 0:
            raise OrchestratorValidationError("top_k must be greater than 0")

        explicit_mode = body.mode.strip().lower() if isinstance(body.mode, str) else None
        if explicit_mode and explicit_mode not in _VALID_MODES:
            raise OrchestratorValidationError("invalid mode; allowed: single, overall, outfit")

        images = body.images or OrchestrateImages()
        intent = route_intent(query, images)
        hints = extract_hints(query, body.context, explicit_mode)
        has_image = images.has_any_image()
        image_roles = images.image_roles()
        await self._metrics.record_chat_request(str(trace_id))

        await self._emit_event(
            event_name="fs.chat.intent_routed",
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            language=language,
            payload={
                "routed_intent": intent,
                "has_image": has_image,
                "image_roles": image_roles,
                "top_k": body.top_k,
                "mode": hints.mode,
                "extracted_filter_keys": hints.filter_keys(),
            },
        )

        if intent in {"style", "hybrid"} and not images.user_outfit:
            raise OrchestratorValidationError("style/hybrid requires images.user_outfit")

        if intent == "chat":
            data = await self._run_chat(
                message=query,
                language=language,
                trace_id=trace_id,
                request_id=request_id,
                session_id=session_id,
            )
        elif intent == "style":
            data = await self._run_style(
                message=query,
                language=language,
                trace_id=trace_id,
                request_id=request_id,
                session_id=session_id,
                images=images,
                context=body.context,
            )
        elif intent == "recommend":
            data = self._run_recommend(
                query=query,
                hints=hints,
                top_k=body.top_k,
            )
        else:
            data = await self._run_hybrid(
                message=query,
                language=language,
                trace_id=trace_id,
                request_id=request_id,
                session_id=session_id,
                images=images,
                context=body.context,
                hints=hints,
                top_k=body.top_k,
            )

        return OrchestrateResponse(
            trace_id=str(trace_id),
            request_id=request_id,
            intent=intent,
            latency_ms=int((time.perf_counter() - started_at) * 1000),
            data=data,
        )

    async def _run_chat(
        self,
        *,
        message: str,
        language: Language,
        trace_id: UUID,
        request_id: str,
        session_id: str,
    ) -> dict[str, Any]:
        started_at = time.perf_counter()
        generation = await self._llm_client.generate_reply(message=message, language=language)
        reply = normalize_chat_reply(generation.reply)
        return {
            "reply": reply,
            "trace_id": str(trace_id),
            "request_id": request_id,
            "session_id": session_id,
            "latency_ms": int((time.perf_counter() - started_at) * 1000),
        }

    async def _run_style(
        self,
        *,
        message: str,
        language: Language,
        trace_id: UUID,
        request_id: str,
        session_id: str,
        images: OrchestrateImages,
        context: OrchestrateContext,
    ) -> dict[str, Any]:
        started_at = time.perf_counter()
        generation = await self._llm_client.generate_style_evaluation(
            message=message,
            language=language,
            image_urls=images.image_urls_for_style(),
            context=context.clean_dict(),
        )
        response_payload: dict[str, Any] = {
            "trace_id": str(trace_id),
            "request_id": request_id,
            "session_id": session_id,
            "latency_ms": int((time.perf_counter() - started_at) * 1000),
            **style_payload_response_dict(generation.payload),
        }
        normalized = normalize_style_response(response_payload)
        validated = StyleChatResponse.model_validate(normalized)
        return validated.model_dump(mode="json")

    def _run_recommend(
        self,
        *,
        query: str,
        hints: ExtractedHints,
        top_k: int,
    ) -> dict[str, Any]:
        filters_model = RecommendFilters(
            category=hints.category,
            gender=hints.gender,
            season=hints.season,
            occasion=hints.occasion,
        )
        filters: RecommendFilters | None = None
        if any(
            value
            for value in (
                filters_model.category,
                filters_model.gender,
                filters_model.season,
                filters_model.occasion,
            )
        ):
            filters = filters_model

        recommend_request = RecommendRequest(
            query=query,
            mode=hints.mode,
            top_k=top_k,
            filters=filters,
        )
        self._recommendation_service.validate_request_or_raise(recommend_request)

        response_filters: dict[str, str] = {}
        if recommend_request.mode == "overall":
            response_filters["category"] = "overall"
        elif filters and filters.category and recommend_request.mode != "outfit":
            response_filters["category"] = filters.category
        if filters and filters.gender:
            response_filters["gender"] = filters.gender
        if filters and filters.season:
            response_filters["season"] = filters.season
        if filters and filters.occasion:
            response_filters["occasion"] = filters.occasion

        if recommend_request.mode == "outfit":
            result = self._recommendation_service.recommend_outfit(recommend_request)
            payload: dict[str, Any] = {
                "query": query,
                "mode": "outfit",
                "top_k": top_k,
                "filters": response_filters,
                "coordinate_sets": [item.model_dump(mode="json") for item in result["coordinate_sets"]],
                "debug": result["debug"].model_dump(mode="json"),
                "upper_results": [item.model_dump(mode="json") for item in result.get("upper_results", [])],
                "bottom_results": [item.model_dump(mode="json") for item in result.get("bottom_results", [])],
            }
            validated = RecommendOutfitResponse.model_validate(payload)
            return validated.model_dump(mode="json")

        result = self._recommendation_service.recommend_single_or_overall(recommend_request)
        mode = "overall" if recommend_request.mode == "overall" else "single"
        payload = {
            "query": query,
            "mode": mode,
            "top_k": top_k,
            "filters": response_filters,
            "results": [item.model_dump(mode="json") for item in result["results"]],
        }
        validated = RecommendSingleResponse.model_validate(payload)
        return validated.model_dump(mode="json")

    async def _run_hybrid(
        self,
        *,
        message: str,
        language: Language,
        trace_id: UUID,
        request_id: str,
        session_id: str,
        images: OrchestrateImages,
        context: OrchestrateContext,
        hints: ExtractedHints,
        top_k: int,
    ) -> dict[str, Any]:
        started_at = time.perf_counter()
        await self._emit_event(
            event_name="fs.chat.hybrid_started",
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            language=language,
            payload={
                "routed_intent": "hybrid",
                "has_image": images.has_any_image(),
                "image_roles": images.image_roles(),
                "top_k": top_k,
                "mode": hints.mode,
                "extracted_filter_keys": hints.filter_keys(),
            },
        )

        try:
            style_data = await self._run_style(
                message=message,
                language=language,
                trace_id=trace_id,
                request_id=request_id,
                session_id=session_id,
                images=images,
                context=context,
            )
            recommendation_data = self._run_recommend(query=message, hints=hints, top_k=top_k)
            summary_model = OrchestrateSummary(
                one_line=style_data.get("one_line", "스타일 분석과 추천을 완료했습니다."),
                next_action=self._build_next_action(recommendation_data),
            )
            latency_ms = int((time.perf_counter() - started_at) * 1000)

            await self._emit_event(
                event_name="fs.chat.hybrid_succeeded",
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                language=language,
                payload={
                    "latency_ms": latency_ms,
                    "style_score": style_data.get("style_score"),
                    "recommendation_hit_count": self._recommendation_hit_count(recommendation_data),
                    "top_k": top_k,
                    "mode": hints.mode,
                },
            )
            return {
                "style": style_data,
                "recommendation": recommendation_data,
                "summary": summary_model.model_dump(mode="json"),
            }
        except Exception as exc:
            await self._emit_event(
                event_name="fs.chat.hybrid_failed",
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                language=language,
                payload={
                    "latency_ms": int((time.perf_counter() - started_at) * 1000),
                    "error_type": exc.__class__.__name__,
                    "top_k": top_k,
                    "mode": hints.mode,
                },
            )
            raise

    async def _emit_event(
        self,
        *,
        event_name: str,
        request_id: str,
        trace_id: UUID,
        session_id: str,
        language: Language,
        payload: dict[str, Any],
    ) -> None:
        event = self._event_logger.create_envelope(
            event_name=event_name,
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            language=language,
            payload=payload,
        )
        await self._event_logger.emit_event(event)

    @staticmethod
    def _detect_language(message: str) -> Language:
        if _HANGUL_PATTERN.search(message):
            return Language.ko
        if _ASCII_ALPHA_PATTERN.search(message):
            return Language.en
        return Language.unknown

    @staticmethod
    def _recommendation_hit_count(recommendation_payload: dict[str, Any]) -> int:
        mode = recommendation_payload.get("mode")
        if mode == "outfit":
            coordinate_sets = recommendation_payload.get("coordinate_sets")
            if isinstance(coordinate_sets, list):
                return len(coordinate_sets)
            return 0
        results = recommendation_payload.get("results")
        if isinstance(results, list):
            return len(results)
        return 0

    @staticmethod
    def _build_next_action(recommendation_payload: dict[str, Any]) -> str:
        mode = recommendation_payload.get("mode")
        if mode == "outfit":
            return "상위 코디 세트에서 1개를 선택해 착장 방향을 확정해보세요."
        return "추천 결과 상위 1~2개를 비교해 다음 시도 아이템을 선택해보세요."
