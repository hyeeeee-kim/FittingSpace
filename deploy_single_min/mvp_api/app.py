from __future__ import annotations

import asyncio
import threading
import time
import re
from io import BytesIO
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, redirect, request, send_from_directory
from flask_cors import CORS
from PIL import Image

from mvp_api.assistant_gateway import AssistantGateway, AssistantServiceError
from mvp_api.decart_service import DecartService
from mvp_api.pipeline import AnalysisPipeline
from mvp_api.photo_tryon_service import PhotoTryOnError, PhotoTryOnService
from mvp_api.telemetry_gateway import TelemetryGateway, TelemetryServiceError
from mvp_api.schemas import (
    AnalyzeInputSummary,
    AnalyzeJobDetailResponse,
    AnalyzeJobListResponse,
    AnalyzeJobStatusResponse,
    AnalyzeResponse,
    AnalyzeSubmitResponse,
    DecartSessionInfo,
    HealthResponse,
    RealtimeAnalysisSummary,
    RealtimeFrameResponse,
    RealtimeSessionState,
    RealtimeStartResponse,
    RealtimeStopResponse,
    RootResponse,
)
from mvp_api.settings import settings
from mvp_api.storage import ArtifactStore


PRODUCT_CATALOG_RELATIVE_PATH = Path("catalog/products.json")
REALTIME_PERSIST_INTERVAL_SEC = 1.0
KST = timezone(timedelta(hours=9), name="KST")
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
CAPTURE_BLOB_PREFIX = "capture"
QWEN_AZIMUTH_MIN = 0.0
QWEN_AZIMUTH_MAX = 359.0
QWEN_ELEVATION_MIN = -30.0
QWEN_ELEVATION_MAX = 60.0
ASSISTANT_STYLE_UPLOAD_PREFIX = "assistant/style_uploads"


class AppValidationError(Exception):
    def __init__(self, detail: Any, status_code: int = 400) -> None:
        super().__init__(str(detail))
        self.detail = detail
        self.status_code = status_code


@dataclass
class _RealtimeSessionConfig:
    gender: str
    height_cm: float
    weight_kg: float
    enable_debug: bool
    request_decart: bool
    decart_enable_override: bool | None
    decart_model: str


@dataclass
class _RealtimeSessionRuntime:
    state: RealtimeSessionState
    config: _RealtimeSessionConfig
    last_front_frame: bytes | None = None
    last_side_frame: bytes | None = None
    last_persist_ts: float = 0.0
    session_log_path: Path | None = None
    telemetry_trace_id: str | None = None


@dataclass
class _AssistantUploadedAsset:
    asset_id: str
    filename: str
    mime_type: str
    width: int
    height: int
    created_at: datetime
    local_path: Path | None = None
    blob_name: str | None = None
    external_url: str | None = None


artifact_store = ArtifactStore(
    settings.storage_root,
    artifact_url_prefix=settings.artifact_url_prefix,
    backend=settings.storage_backend,
    azure_blob_connection_string=settings.azure_blob_connection_string,
    azure_blob_container=settings.azure_blob_container,
    azure_blob_prefix=settings.azure_blob_prefix,
    azure_blob_public_base_url=settings.azure_blob_public_base_url,
)
pipeline = AnalysisPipeline(artifact_store)
decart_service = DecartService(settings)
photo_tryon_service = PhotoTryOnService(settings)
assistant_gateway = AssistantGateway(settings)
telemetry_gateway = TelemetryGateway(settings)

_assistant_uploads_lock = threading.Lock()
_assistant_uploaded_assets: dict[str, _AssistantUploadedAsset] = {}

_realtime_lock = threading.Lock()
_realtime_sessions: dict[str, _RealtimeSessionRuntime] = {}

_jobs_lock = threading.Lock()
_jobs: dict[str, AnalyzeJobStatusResponse] = {}
_job_results: dict[str, AnalyzeResponse] = {}


app = Flask(__name__, static_folder=None)
CORS(app, origins=settings.cors_allow_origins if settings.cors_allow_origins else "*")

web_dir = (Path(__file__).resolve().parent.parent / "web").resolve()


@app.errorhandler(AppValidationError)
def _handle_app_validation_error(exc: AppValidationError):
    return jsonify({"detail": exc.detail}), exc.status_code


@app.errorhandler(404)
def _handle_not_found(_):
    return jsonify({"detail": "not found"}), 404


@app.errorhandler(405)
def _handle_method_not_allowed(_):
    return jsonify({"detail": "method not allowed"}), 405


@app.errorhandler(Exception)
def _handle_unexpected_error(exc: Exception):
    return jsonify({"detail": f"internal error: {exc}"}), 500


@app.route("/", methods=["GET"])
def root():
    if web_dir.exists():
        return redirect("/ui/", code=302)
    return root_api()


@app.route("/api", methods=["GET"])
def root_api():
    response = RootResponse(
        name="AIBody Flask API",
        version="0.3.0",
        ui_url="/ui",
        docs_url="/docs",
        health_url="/health",
        analyze_sync_url="/v1/analyze",
        analyze_submit_url="/v1/analyze/submit",
        realtime_start_url="/v1/realtime/start",
    )
    return _json_model(response)


@app.route("/health", methods=["GET"])
def health():
    response = HealthResponse(
        status="ok",
        decart_enabled_default=settings.decart_enabled_default,
        decart_mock_mode=settings.decart_mock_mode,
        storage_root=str(settings.storage_root),
        storage_backend=artifact_store.backend,
        queue_max_size=settings.queue_max_size,
    )
    return _json_model(response)


@app.route("/v1/config", methods=["GET"])
def config_info():
    return jsonify(
        {
            "app_env": settings.app_env,
            "storage_root": str(settings.storage_root),
            "storage_backend": artifact_store.backend,
            "artifact_url_prefix": settings.artifact_url_prefix,
            "max_upload_mb": settings.max_upload_mb,
            "queue_max_size": settings.queue_max_size,
            "azure_blob_container": settings.azure_blob_container,
            "azure_blob_prefix": settings.azure_blob_prefix,
            "azure_blob_public_base_url": settings.azure_blob_public_base_url,
            "decart_enabled_default": settings.decart_enabled_default,
            "decart_mock_mode": settings.decart_mock_mode,
            "decart_base_url": settings.decart_base_url,
            "decart_session_path": settings.decart_session_path,
            "cors_allow_origins": settings.cors_allow_origins,
            "photo_background_container": settings.photo_background_container,
            "photo_catvton_configured": bool(settings.photo_catvton_api_url and settings.photo_catvton_api_key),
            "photo_qwen_configured": bool(settings.photo_qwen_space_id),
            "assistant_configured": assistant_gateway.is_configured,
            "telemetry_collect_configured": telemetry_gateway.is_configured,
        }
    )


@app.route("/v1/assistant/health", methods=["GET"])
def assistant_health():
    request_id = uuid.uuid4().hex
    started = time.perf_counter()

    if not assistant_gateway.is_configured:
        return _assistant_error_response(
            code="ASSISTANT_UNAVAILABLE",
            message="assistant service is not configured",
            request_id=request_id,
            intent="health",
            status_code=503,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )

    try:
        health_payload = assistant_gateway.health()
    except AssistantServiceError as exc:
        return _assistant_error_response(
            code="ASSISTANT_UNAVAILABLE",
            message=str(exc),
            request_id=request_id,
            intent="health",
            status_code=503,
            retryable=exc.retryable,
            latency_ms=_elapsed_ms(started),
            details={"upstream_status": exc.upstream_status} if exc.upstream_status else {},
        )

    return _assistant_success_response(
        {
            "assistant_service": "up",
            "chat": True,
            "recommend": True,
            "orchestrate": True,
            "style": True,
            "upstream": health_payload,
        },
        request_id=request_id,
        source="llm",
        intent="health",
        latency_ms=_elapsed_ms(started),
    )


@app.route("/v1/assistant/chat", methods=["POST"])
def assistant_chat():
    request_id = uuid.uuid4().hex
    started = time.perf_counter()
    payload = request.get_json(silent=True) or {}

    message = str(payload.get("message") or "").strip()
    if not message:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message="message is required",
            request_id=request_id,
            intent="chat",
            status_code=400,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )

    session_id = str(payload.get("session_id") or "").strip() or uuid.uuid4().hex
    page = str(payload.get("page") or "catalog").strip().lower() or "catalog"
    selected_product_code = str(payload.get("selected_product_code") or "").strip()
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    selected_product = _load_catalog_item_safe(selected_product_code)
    composed_message = _build_assistant_chat_message(
        message=message,
        page=page,
        selected_product=selected_product,
        context=context,
    )

    try:
        upstream = assistant_gateway.chat(message=composed_message, session_id=session_id)
    except AssistantServiceError as exc:
        if _assistant_should_fallback(exc):
            fallback_reply = "현재 FitMate 응답이 지연되고 있습니다. 상품명이나 상품 코드를 검색해보세요."
            return _assistant_success_response(
                {
                    "reply": fallback_reply,
                    "session_id": session_id,
                    "recommended_product_codes": [],
                    "ui_actions": [],
                },
                request_id=request_id,
                session_id=session_id,
                source="fallback",
                intent="chat",
                latency_ms=_elapsed_ms(started),
            )
        return _assistant_error_response(
            code="ASSISTANT_UPSTREAM_ERROR",
            message=str(exc),
            request_id=request_id,
            session_id=session_id,
            intent="chat",
            status_code=400 if exc.status_code == 400 else 502,
            retryable=exc.retryable,
            latency_ms=_elapsed_ms(started),
            details={"upstream_status": exc.upstream_status} if exc.upstream_status else {},
        )

    reply = str(upstream.get("reply") or "").strip()
    if not reply:
        reply = "지금은 답변을 정리하지 못했습니다. 다른 질문으로 다시 시도해보세요."

    return _assistant_success_response(
        {
            "reply": reply,
            "session_id": str(upstream.get("session_id") or session_id).strip() or session_id,
            "recommended_product_codes": [],
            "ui_actions": [],
        },
        request_id=request_id,
        trace_id=str(upstream.get("trace_id") or "").strip() or None,
        session_id=str(upstream.get("session_id") or session_id).strip() or session_id,
        source="llm",
        intent="chat",
        latency_ms=_elapsed_ms(started, upstream.get("latency_ms")),
    )


@app.route("/v1/assistant/recommend", methods=["POST"])
def assistant_recommend():
    request_id = uuid.uuid4().hex
    started = time.perf_counter()
    payload = request.get_json(silent=True) or {}

    raw_mode = str(payload.get("mode") or "single").strip().lower() or "single"
    if raw_mode not in {"single", "overall", "outfit"}:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message="mode must be one of: single, overall, outfit",
            request_id=request_id,
            intent="recommend",
            status_code=400,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )

    raw_top_k = payload.get("top_k", 3)
    try:
        top_k = int(raw_top_k)
    except Exception:
        top_k = 3
    if top_k < 1 or top_k > 12:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message="top_k must be between 1 and 12",
            request_id=request_id,
            intent="recommend",
            status_code=400,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )

    session_id = str(payload.get("session_id") or "").strip() or uuid.uuid4().hex
    selected_product_code = str(payload.get("selected_product_code") or "").strip()
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    selected_product = _load_catalog_item_safe(selected_product_code)
    query = _build_assistant_recommend_query(
        raw_query=str(payload.get("query") or "").strip(),
        mode=raw_mode,
        selected_product=selected_product,
        context=context,
    )
    filters = _build_assistant_recommend_filters(context=context, selected_product=selected_product, mode=raw_mode)

    try:
        upstream = assistant_gateway.recommend(query=query, mode=raw_mode, top_k=top_k, filters=filters)
        mapped = _map_assistant_recommendation_payload(
            upstream_payload=upstream,
            selected_product_code=selected_product_code,
            top_k=top_k,
        )
    except AssistantServiceError as exc:
        if _assistant_should_fallback(exc):
            return _assistant_success_response(
                _build_assistant_fallback_recommendation_payload(
                    top_k=top_k,
                    mode=raw_mode,
                    selected_product_code=selected_product_code,
                    context=context,
                    query=query,
                ),
                request_id=request_id,
                session_id=session_id,
                source="fallback",
                intent="recommend",
                latency_ms=_elapsed_ms(started),
            )
        return _assistant_error_response(
            code="ASSISTANT_UPSTREAM_ERROR",
            message=str(exc),
            request_id=request_id,
            session_id=session_id,
            intent="recommend",
            status_code=400 if exc.status_code == 400 else 502,
            retryable=exc.retryable,
            latency_ms=_elapsed_ms(started),
            details={"upstream_status": exc.upstream_status} if exc.upstream_status else {},
        )
    except AppValidationError:
        raise
    except Exception:  # noqa: BLE001
        return _assistant_success_response(
            _build_assistant_fallback_recommendation_payload(
                top_k=top_k,
                mode=raw_mode,
                selected_product_code=selected_product_code,
                context=context,
                query=query,
                fallback_reason="일부 추천 결과를 표시할 수 없어 기본 추천으로 대체했습니다.",
            ),
            request_id=request_id,
            session_id=session_id,
            source="fallback",
            intent="recommend",
            latency_ms=_elapsed_ms(started),
        )

    if not mapped.get("recommendations"):
        mapped = _build_assistant_fallback_recommendation_payload(
            top_k=top_k,
            mode=raw_mode,
            selected_product_code=selected_product_code,
            context=context,
            query=query,
            fallback_reason="현재 AI 추천이 지연되고 있어 기본 추천 상품을 보여드립니다.",
        )
        source = "fallback"
    else:
        source = "llm"

    return _assistant_success_response(
        mapped,
        request_id=request_id,
        session_id=session_id,
        source=source,
        intent="recommend",
        latency_ms=_elapsed_ms(started),
    )


@app.route("/v1/assistant/orchestrate", methods=["POST"])
def assistant_orchestrate():
    request_id = uuid.uuid4().hex
    started = time.perf_counter()
    payload = request.get_json(silent=True) or {}

    message = str(payload.get("message") or "").strip()
    if not message:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message="message is required",
            request_id=request_id,
            intent="orchestrate",
            status_code=400,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )

    raw_top_k = payload.get("top_k", 5)
    try:
        top_k = int(raw_top_k)
    except Exception:
        top_k = 5
    if top_k < 1 or top_k > 12:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message="top_k must be between 1 and 12",
            request_id=request_id,
            intent="orchestrate",
            status_code=400,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )

    session_id = str(payload.get("session_id") or "").strip() or uuid.uuid4().hex
    raw_mode = str(payload.get("mode") or "").strip().lower()
    if raw_mode and raw_mode not in {"single", "overall", "outfit"}:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message="mode must be one of: single, overall, outfit",
            request_id=request_id,
            intent="orchestrate",
            status_code=400,
            retryable=False,
            latency_ms=_elapsed_ms(started),
            session_id=session_id,
        )

    page = str(payload.get("page") or "fitmate").strip().lower() or "fitmate"
    selected_product_code = str(payload.get("selected_product_code") or "").strip()
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    selected_product = _load_catalog_item_safe(selected_product_code)
    orchestrate_context = _build_assistant_orchestrate_context(context=context, selected_product=selected_product)
    orchestrate_images = _build_assistant_orchestrate_images(payload.get("images"))

    try:
        upstream = assistant_gateway.orchestrate(
            message=message,
            top_k=top_k,
            mode=raw_mode or None,
            context=orchestrate_context,
            images=orchestrate_images,
        )
        mapped = _map_assistant_orchestrate_payload(
            upstream_payload=upstream,
            selected_product_code=selected_product_code,
            top_k=top_k,
            session_id=session_id,
        )
    except AssistantServiceError as exc:
        if _assistant_should_fallback(exc):
            return _assistant_success_response(
                {
                    "intent": "chat",
                    "page": page,
                    "reply": "현재 FitMate 응답이 지연되고 있습니다. 잠시 후 다시 시도해보세요.",
                    "recommendations": [],
                    "coordinate_sets": [],
                    "style": None,
                    "summary": None,
                    "ui_actions": [],
                    "fallback": True,
                },
                request_id=request_id,
                session_id=session_id,
                source="fallback",
                intent="orchestrate",
                latency_ms=_elapsed_ms(started),
            )
        return _assistant_error_response(
            code="ASSISTANT_UPSTREAM_ERROR",
            message=str(exc),
            request_id=request_id,
            session_id=session_id,
            intent="orchestrate",
            status_code=400 if exc.status_code == 400 else 502,
            retryable=exc.retryable,
            latency_ms=_elapsed_ms(started),
            details={"upstream_status": exc.upstream_status} if exc.upstream_status else {},
        )
    except AppValidationError:
        raise
    except Exception as exc:  # noqa: BLE001
        return _assistant_error_response(
            code="UPSTREAM_BAD_RESPONSE",
            message=str(exc),
            request_id=request_id,
            session_id=session_id,
            intent="orchestrate",
            status_code=502,
            retryable=True,
            latency_ms=_elapsed_ms(started),
        )

    return _assistant_success_response(
        mapped,
        request_id=request_id,
        trace_id=str(upstream.get("trace_id") or "").strip() or None,
        session_id=session_id,
        source="llm",
        intent="orchestrate",
        latency_ms=_elapsed_ms(started, upstream.get("latency_ms")),
    )


@app.route("/v1/assistant/uploads/style-image", methods=["POST"])
def assistant_upload_style_image():
    request_id = uuid.uuid4().hex
    started = time.perf_counter()

    upload = request.files.get("image") or request.files.get("file")
    if upload is None:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message="image file is required",
            request_id=request_id,
            intent="style_upload",
            status_code=400,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )

    content = upload.read()
    filename = upload.filename or "style-image.jpg"
    session_id = str(request.form.get("session_id") or "").strip()
    page = str(request.form.get("page") or request.form.get("source_page") or "fitmate").strip().lower() or "fitmate"
    selected_product_code = str(request.form.get("selected_product_code") or "").strip()
    anonymous_id = str(request.form.get("anonymous_id") or "").strip()
    locale = str(request.form.get("locale") or "").strip()
    language = str(request.form.get("language") or "").strip().lower()
    trace_id = str(uuid.uuid4())
    try:
        _validate_uploaded_image(frame_filename=filename, content=content, field_name="image")
        asset = _store_assistant_uploaded_asset(
            filename=filename,
            content=content,
            mime_type=upload.mimetype or "image/jpeg",
            metadata=_build_blob_metadata(
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                anonymous_id=anonymous_id,
                locale=locale,
                language=language,
                page=page,
                selected_product_code=selected_product_code,
                asset_type="style_upload",
                stage="style_upload",
            ),
        )
    except AppValidationError as exc:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message=str(exc.detail),
            request_id=request_id,
            intent="style_upload",
            status_code=exc.status_code,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )
    except Exception as exc:  # noqa: BLE001
        return _assistant_error_response(
            code="UPLOAD_FAILED",
            message=str(exc),
            request_id=request_id,
            intent="style_upload",
            status_code=502,
            retryable=True,
            latency_ms=_elapsed_ms(started),
        )

    return _assistant_success_response(
        {
            "asset_id": asset.asset_id,
            "image_url": _assistant_asset_preview_url(asset.asset_id),
            "mime_type": asset.mime_type,
            "width": asset.width,
            "height": asset.height,
        },
        request_id=request_id,
        source="bff",
        intent="style_upload",
        latency_ms=_elapsed_ms(started),
    )


@app.route("/v1/assistant/style", methods=["POST"])
def assistant_style():
    request_id = uuid.uuid4().hex
    started = time.perf_counter()
    payload = request.get_json(silent=True) or {}

    message = str(payload.get("message") or "").strip()
    if not message:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message="message is required",
            request_id=request_id,
            intent="style",
            status_code=400,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )

    session_id = str(payload.get("session_id") or "").strip() or uuid.uuid4().hex
    selected_product_code = str(payload.get("selected_product_code") or "").strip()
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    selected_product = _load_catalog_item_safe(selected_product_code)

    raw_images = payload.get("images") if isinstance(payload.get("images"), dict) else {}
    try:
        style_images = _build_assistant_style_images(raw_images=raw_images, selected_product=selected_product)
    except AppValidationError as exc:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message=str(exc.detail),
            request_id=request_id,
            session_id=session_id,
            intent="style",
            status_code=exc.status_code,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )

    style_context = _build_assistant_orchestrate_context(context=context, selected_product=selected_product)

    try:
        upstream = assistant_gateway.style(
            message=message,
            session_id=session_id,
            images=style_images,
            context=style_context,
        )
        mapped = _map_assistant_style_payload(upstream)
    except AssistantServiceError as exc:
        if _assistant_should_fallback(exc):
            return _assistant_success_response(
                {
                    "review": {
                        "one_line": "Image review is temporarily unavailable. Try again in a moment.",
                        "style_score": None,
                        "strengths": [],
                        "cautions": [],
                    },
                    "tpo": {"primary": [], "secondary": [], "avoid": []},
                    "minimal_change": None,
                    "fallback": True,
                },
                request_id=request_id,
                session_id=session_id,
                source="fallback",
                intent="style",
                latency_ms=_elapsed_ms(started),
            )
        return _assistant_error_response(
            code="ASSISTANT_UPSTREAM_ERROR",
            message=str(exc),
            request_id=request_id,
            session_id=session_id,
            intent="style",
            status_code=400 if exc.status_code == 400 else 502,
            retryable=exc.retryable,
            latency_ms=_elapsed_ms(started),
            details={"upstream_status": exc.upstream_status} if exc.upstream_status else {},
        )
    except AppValidationError as exc:
        return _assistant_error_response(
            code="VALIDATION_ERROR",
            message=str(exc.detail),
            request_id=request_id,
            session_id=session_id,
            intent="style",
            status_code=exc.status_code,
            retryable=False,
            latency_ms=_elapsed_ms(started),
        )
    except Exception as exc:  # noqa: BLE001
        return _assistant_error_response(
            code="UPSTREAM_BAD_RESPONSE",
            message=str(exc),
            request_id=request_id,
            session_id=session_id,
            intent="style",
            status_code=502,
            retryable=True,
            latency_ms=_elapsed_ms(started),
        )

    return _assistant_success_response(
        mapped,
        request_id=request_id,
        trace_id=str(upstream.get("trace_id") or "").strip() or None,
        session_id=str(upstream.get("session_id") or session_id).strip() or session_id,
        source="llm",
        intent="style",
        latency_ms=_elapsed_ms(started, upstream.get("latency_ms")),
    )


@app.route("/v1/assistant/assets/<asset_id>", methods=["GET"])
def assistant_asset_file(asset_id: str):
    asset = _get_assistant_uploaded_asset(asset_id)
    if asset is None:
        raise AppValidationError("assistant asset not found", status_code=404)

    if asset.local_path is not None:
        if not asset.local_path.exists():
            raise AppValidationError("assistant asset not found", status_code=404)
        return Response(asset.local_path.read_bytes(), mimetype=asset.mime_type)

    if asset.blob_name:
        payload = artifact_store.download_blob_bytes(asset.blob_name)
        if payload is None:
            raise AppValidationError("assistant asset not found", status_code=404)
        content, content_type = payload
        return Response(content, mimetype=content_type or asset.mime_type)

    raise AppValidationError("assistant asset not found", status_code=404)


@app.route("/v1/decart/session", methods=["POST"])
def create_decart_session():
    request_decart = _form_bool("request_decart", True)
    decart_enable_override = _form_optional_bool("decart_enable_override")
    decart_model = _form_str("decart_model", "lucy_2_rt")
    info = _run_async(
        decart_service.create_realtime_session(
            requested=request_decart,
            enable_override=decart_enable_override,
            model=decart_model,
        )
    )
    return _json_model(info)


@app.route("/v1/decart/client-token", methods=["POST"])
def create_decart_client_token():
    request_decart = _form_bool("request_decart", True)
    decart_enable_override = _form_optional_bool("decart_enable_override")
    decart_model = _form_str("decart_model", "lucy_2_rt")
    info = _run_async(
        decart_service.create_client_token(
            requested=request_decart,
            enable_override=decart_enable_override,
            model=decart_model,
        )
    )
    return _json_model(info)


@app.route("/v1/analyze", methods=["POST"])
def analyze():
    payload = _read_analyze_input()
    response = _execute_analysis(payload)
    return _json_model(response)


@app.route("/v1/analyze/submit", methods=["POST"])
def analyze_submit():
    payload = _read_analyze_input()
    now = datetime.now(timezone.utc)
    job_id = uuid.uuid4().hex
    input_summary = AnalyzeInputSummary(
        gender=payload["gender"],
        height_cm=payload["height_cm"],
        weight_kg=payload["weight_kg"],
        front_filename=payload["front_filename"],
        side_filename=payload["side_filename"],
        enable_debug=payload["enable_debug"],
        request_decart=payload["request_decart"],
        decart_model=payload["decart_model"],
    )
    status = AnalyzeJobStatusResponse(
        job_id=job_id,
        status="processing",
        created_at=now,
        updated_at=now,
        input_summary=input_summary,
        result_url=f"/v1/analyze/jobs/{job_id}/result",
    )
    with _jobs_lock:
        _jobs[job_id] = status

    try:
        result = _execute_analysis(payload)
        with _jobs_lock:
            done = _jobs[job_id]
            done.status = "completed"
            done.updated_at = datetime.now(timezone.utc)
            done.request_id = result.request_id
            _job_results[job_id] = result
    except Exception as exc:  # noqa: BLE001
        with _jobs_lock:
            failed = _jobs[job_id]
            failed.status = "failed"
            failed.updated_at = datetime.now(timezone.utc)
            failed.error = str(exc)
        raise

    response = AnalyzeSubmitResponse(
        job_id=job_id,
        status="completed",
        status_url=f"/v1/analyze/jobs/{job_id}",
        result_url=f"/v1/analyze/jobs/{job_id}/result",
        queue_size=0,
    )
    return _json_model(response)


@app.route("/v1/analyze/jobs", methods=["GET"])
def analyze_jobs():
    limit = _query_int("limit", 20, minimum=1, maximum=200)
    with _jobs_lock:
        jobs = list(_jobs.values())
    jobs = sorted(jobs, key=lambda item: item.created_at, reverse=True)
    response = AnalyzeJobListResponse(jobs=jobs[:limit])
    return _json_model(response)


@app.route("/v1/analyze/jobs/<job_id>", methods=["GET"])
def analyze_job_detail(job_id: str):
    with _jobs_lock:
        status = _jobs.get(job_id)
        result = _job_results.get(job_id)
    if status is None:
        raise AppValidationError("job not found", status_code=404)
    response = AnalyzeJobDetailResponse(job=status, result=result)
    return _json_model(response)


@app.route("/v1/analyze/jobs/<job_id>/status", methods=["GET"])
def analyze_job_status(job_id: str):
    with _jobs_lock:
        status = _jobs.get(job_id)
    if status is None:
        raise AppValidationError("job not found", status_code=404)
    return _json_model(status)


@app.route("/v1/analyze/jobs/<job_id>/result", methods=["GET"])
def analyze_job_result(job_id: str):
    with _jobs_lock:
        status = _jobs.get(job_id)
        result = _job_results.get(job_id)
    if status is None:
        raise AppValidationError("job not found", status_code=404)
    if status.status == "failed":
        raise AppValidationError({"status": status.status, "error": status.error}, status_code=409)
    if status.status != "completed":
        raise AppValidationError({"status": status.status, "message": "job not finished"}, status_code=409)
    if result is None:
        raise AppValidationError("job completed but result missing", status_code=500)
    return _json_model(result)


@app.route("/v1/products", methods=["GET"])
def list_products():
    items = _load_product_catalog_items()
    return jsonify(
        {
            "count": len(items),
            "items": [
                {
                    "code": item.get("code"),
                    "name": item.get("name"),
                    "price": item.get("price"),
                    "summary": item.get("summary"),
                    "category": item.get("category"),
                    "gender": item.get("gender"),
                    "style_tags": item.get("style_tags") or [],
                    "thumbnail_url": item.get("thumbnail_url"),
                    "reference_image_url": item.get("reference_image_url"),
                    "reference_image_fetch_url": f"/v1/products/{item.get('code')}/reference-image",
                    "aliases": item.get("aliases") or [],
                }
                for item in items
            ],
        }
    )


@app.route("/v1/products/<product_code>", methods=["GET"])
def get_product(product_code: str):
    query = product_code.strip()
    if not query:
        raise AppValidationError("product_code is required", status_code=400)

    items = _load_product_catalog_items()
    target = _find_catalog_item(items, query)
    if target is None:
        raise AppValidationError(f"product not found: {query}", status_code=404)
    target = _expand_catalog_item_images(target)

    return jsonify(
        {
            "code": target.get("code"),
            "name": target.get("name"),
            "price": target.get("price"),
            "summary": target.get("summary"),
            "category": target.get("category"),
            "gender": target.get("gender"),
            "style_tags": target.get("style_tags") or [],
            "thumbnail_url": target.get("thumbnail_url"),
            "prompt": target.get("prompt"),
            "reference_image_url": target.get("reference_image_url"),
            "reference_image_fetch_url": f"/v1/products/{target.get('code')}/reference-image",
            "all_images": target.get("all_images") or [],
            "look_images": target.get("look_images") or [],
            "product_images": target.get("product_images") or [],
            "aliases": target.get("aliases") or [],
        }
    )


@app.route("/v1/products/<product_code>/reference-image", methods=["GET"])
def get_product_reference_image(product_code: str):
    query = product_code.strip()
    if not query:
        raise AppValidationError("product_code is required", status_code=400)

    items = _load_product_catalog_items()
    target = _find_catalog_item(items, query)
    if target is None:
        raise AppValidationError(f"product not found: {query}", status_code=404)
    target = _expand_catalog_item_images(target)

    reference_url = str(target.get("reference_image_url") or "").strip()
    if not reference_url:
        raise AppValidationError(f"reference image missing: {target.get('code')}", status_code=404)

    try:
        request_obj = urllib.request.Request(reference_url, headers={"User-Agent": "deploy_single_min/1.0"})
        with urllib.request.urlopen(request_obj, timeout=20.0) as upstream:
            content = upstream.read()
            content_type = upstream.headers.get_content_type() or "image/jpeg"
    except (urllib.error.URLError, ValueError) as exc:
        raise AppValidationError(f"reference image fetch failed: {exc}", status_code=502) from exc

    return Response(content, mimetype=content_type)


@app.route("/v1/photo/backgrounds", methods=["GET"])
def list_photo_backgrounds():
    limit = _query_int("limit", 18, minimum=1, maximum=100)
    try:
        backgrounds = photo_tryon_service.list_backgrounds(limit=limit)
    except PhotoTryOnError as exc:
        return jsonify({"success": False, "message": str(exc)}), 503

    return jsonify(
        {
            "success": True,
            "backgrounds": [
                {
                    "filename": item["filename"],
                    "size": item.get("size"),
                    "captured_at": item.get("captured_at"),
                    "image_url": f"/v1/photo/backgrounds/files/{urllib.parse.quote(item['filename'], safe='/')}",
                }
                for item in backgrounds
            ],
        }
    )


@app.route("/v1/photo/backgrounds/files/<path:filename>", methods=["GET"])
def get_photo_background_file(filename: str):
    try:
        content, content_type = photo_tryon_service.get_background_image(filename)
    except PhotoTryOnError as exc:
        raise AppValidationError(str(exc), status_code=404) from exc
    return Response(content, mimetype=content_type)


@app.route("/v1/photo/results/<stage>/<path:filename>", methods=["GET"])
def get_photo_result_file(stage: str, filename: str):
    try:
        if stage == "catvton":
            content, content_type = photo_tryon_service.get_catvton_result(filename)
        elif stage == "qwen":
            content, content_type = photo_tryon_service.get_qwen_result(filename)
        else:
            raise AppValidationError("invalid photo result stage", status_code=400)
    except PhotoTryOnError as exc:
        raise AppValidationError(str(exc), status_code=404) from exc
    return Response(content, mimetype=content_type)


@app.route("/v1/photo/segment", methods=["POST"])
def photo_segment():
    upload = request.files.get("photo") or request.files.get("file")
    if upload is None:
        return jsonify({"success": False, "message": "No file uploaded."}), 400

    content = upload.read()
    filename = upload.filename or "photo.jpg"
    _validate_uploaded_image(frame_filename=filename, content=content, field_name="photo")

    try:
        result = photo_tryon_service.segment_image(filename=filename, content=content)
    except PhotoTryOnError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400

    return jsonify(
        {
            "success": True,
            "message": "Step 1 complete: person segmented.",
            **result,
        }
    )


@app.route("/v1/photo/fit", methods=["POST"])
def photo_fit():
    request_id = uuid.uuid4().hex
    payload = request.get_json(silent=True) or {}
    seg_filename = str(payload.get("seg_filename") or "").strip()
    garment_image_url = str(payload.get("garment_image_url") or payload.get("garment_image_blob") or "").strip()
    product_code = str(payload.get("product_code") or "").strip()
    background_filename = str(payload.get("background_filename") or "").strip()
    session_id = str(payload.get("session_id") or "").strip()
    anonymous_id = str(payload.get("anonymous_id") or "").strip()
    locale = str(payload.get("locale") or "").strip()
    language = str(payload.get("language") or "").strip().lower()
    original_width = payload.get("original_width")
    original_height = payload.get("original_height")
    trace_id = str(uuid.uuid4())

    if not seg_filename or not garment_image_url or not background_filename:
        return jsonify({"success": False, "message": "Missing segmentation, garment image, or background."}), 400
    try:
        width = int(original_width)
        height = int(original_height)
    except Exception:
        return jsonify({"success": False, "message": "original_width and original_height are required."}), 400

    _emit_telemetry_event(
        event_name="fs.fit.tryon_started",
        session_id=session_id or trace_id,
        request_id=request_id,
        trace_id=trace_id,
        anonymous_id=anonymous_id,
        locale=locale,
        language=language,
        page="detail",
        selected_product_code=product_code,
        payload={
            "stage": "catvton",
            "seg_filename": seg_filename,
            "background_filename": background_filename,
        },
    )

    try:
        result = photo_tryon_service.run_fit(
            seg_filename=seg_filename,
            garment_image_url=garment_image_url,
            product_code=product_code,
            background_filename=background_filename,
            original_width=width,
            original_height=height,
            metadata=_build_blob_metadata(
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                anonymous_id=anonymous_id,
                locale=locale,
                language=language,
                page="detail",
                selected_product_code=product_code,
                asset_type="tryon_catvton_result",
                stage="catvton",
            ),
        )
    except PhotoTryOnError as exc:
        _emit_telemetry_event(
            event_name="fs.fit.tryon_failed",
            session_id=session_id or trace_id,
            request_id=request_id,
            trace_id=trace_id,
            anonymous_id=anonymous_id,
            locale=locale,
            language=language,
            page="detail",
            selected_product_code=product_code,
            payload={
                "stage": "catvton",
                "error_message": str(exc),
                "background_filename": background_filename,
            },
        )
        return jsonify({"success": False, "message": str(exc)}), 400

    return jsonify(
        {
            "success": True,
            "message": "Step 2 complete: virtual fitting applied.",
            "request_id": request_id,
            "trace_id": trace_id,
            **result,
        }
    )


@app.route("/v1/photo/qwen", methods=["POST"])
def photo_qwen():
    request_id = uuid.uuid4().hex
    payload = request.get_json(silent=True) or {}
    result_file = str(payload.get("result_file") or "").strip()
    session_id = str(payload.get("session_id") or "").strip()
    product_code = str(payload.get("product_code") or "").strip()
    anonymous_id = str(payload.get("anonymous_id") or "").strip()
    locale = str(payload.get("locale") or "").strip()
    language = str(payload.get("language") or "").strip().lower()
    trace_id = str(uuid.uuid4())
    try:
        azimuth = float(payload.get("azimuth", 0))
        elevation = float(payload.get("elevation", 0))
    except Exception:
        return jsonify({"success": False, "message": "azimuth and elevation must be numeric."}), 400

    if not result_file:
        return jsonify({"success": False, "message": "result_file is required."}), 400
    if azimuth < QWEN_AZIMUTH_MIN or azimuth > QWEN_AZIMUTH_MAX:
        return jsonify({"success": False, "message": f"azimuth must be between {int(QWEN_AZIMUTH_MIN)} and {int(QWEN_AZIMUTH_MAX)} degrees."}), 400
    if elevation < QWEN_ELEVATION_MIN or elevation > QWEN_ELEVATION_MAX:
        return jsonify({"success": False, "message": f"elevation must be between {int(QWEN_ELEVATION_MIN)} and {int(QWEN_ELEVATION_MAX)} degrees."}), 400

    try:
        result = photo_tryon_service.run_qwen(
            result_file=result_file,
            azimuth=azimuth,
            elevation=elevation,
            metadata=_build_blob_metadata(
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                anonymous_id=anonymous_id,
                locale=locale,
                language=language,
                page="detail",
                selected_product_code=product_code,
                asset_type="tryon_qwen_result",
                stage="qwen",
            ),
        )
    except PhotoTryOnError as exc:
        _emit_telemetry_event(
            event_name="fs.fit.tryon_failed",
            session_id=session_id or trace_id,
            request_id=request_id,
            trace_id=trace_id,
            anonymous_id=anonymous_id,
            locale=locale,
            language=language,
            page="detail",
            selected_product_code=product_code,
            payload={
                "stage": "qwen",
                "error_message": str(exc),
                "result_file": result_file,
            },
        )
        return jsonify({"success": False, "message": str(exc)}), 400

    return jsonify(
        {
            "success": True,
            "message": "Step 3 complete: Qwen output generated.",
            "request_id": request_id,
            "trace_id": trace_id,
            **result,
        }
    )


@app.route("/v1/captures", methods=["GET"])
def list_capture_images():
    limit = _query_int("limit", 18, minimum=1, maximum=100)
    items = artifact_store.list_blobs(f"{CAPTURE_BLOB_PREFIX}/", limit=limit)
    if artifact_store.backend != "blob":
        raise AppValidationError("capture storage requires blob backend", status_code=503)

    return jsonify(
        {
            "count": len(items),
            "items": [
                {
                    "filename": Path(str(item.get("name") or "")).name,
                    "blob_name": item.get("name"),
                    "size": item.get("size"),
                    "captured_at": item.get("last_modified").isoformat() if item.get("last_modified") else None,
                    "image_url": f"/v1/captures/files/{urllib.parse.quote(Path(str(item.get('name') or '')).name)}",
                }
                for item in items
            ],
        }
    )


@app.route("/v1/captures", methods=["POST"])
def upload_capture_image():
    if artifact_store.backend != "blob":
        raise AppValidationError("capture storage requires blob backend", status_code=503)

    capture_file = request.files.get("capture_image")
    if capture_file is None:
        raise AppValidationError("capture_image is required", status_code=400)

    capture_bytes = capture_file.read()
    capture_filename = capture_file.filename or "capture.jpg"
    _validate_uploaded_image(frame_filename=capture_filename, content=capture_bytes, field_name="capture_image")

    product_code = _form_str("product_code", "").strip()
    session_id = _form_str("session_id", "").strip()
    blob_name = f"{CAPTURE_BLOB_PREFIX}/{_build_capture_filename(capture_filename, product_code=product_code, session_id=session_id)}"
    saved_blob_name = artifact_store.save_blob_bytes(
        blob_name,
        capture_bytes,
        content_type=capture_file.mimetype or "image/jpeg",
        metadata={key: value for key, value in {"product_code": product_code, "session_id": session_id}.items() if value},
    )
    if not saved_blob_name:
        raise AppValidationError("capture upload failed", status_code=502)

    return jsonify(
        {
            "ok": True,
            "filename": Path(saved_blob_name).name,
            "blob_name": saved_blob_name,
            "image_url": f"/v1/captures/files/{urllib.parse.quote(Path(saved_blob_name).name)}",
        }
    )


@app.route("/v1/captures/files/<path:filename>", methods=["GET"])
def get_capture_image(filename: str):
    normalized_name = Path(str(filename or "")).name
    if not normalized_name or normalized_name != str(filename or ""):
        raise AppValidationError("invalid capture filename", status_code=400)

    payload = artifact_store.download_blob_bytes(f"{CAPTURE_BLOB_PREFIX}/{normalized_name}")
    if payload is None:
        raise AppValidationError("capture image not found", status_code=404)

    content, content_type = payload
    return Response(content, mimetype=content_type or "image/jpeg")


@app.route("/v1/realtime/start", methods=["POST"])
def realtime_start():
    gender = _form_str_required("gender").strip().lower()
    height_cm = _form_float_required("height_cm")
    weight_kg = _form_float_required("weight_kg")
    enable_debug = _form_bool("enable_debug", False)
    request_decart = _form_bool("request_decart", True)
    decart_enable_override = _form_optional_bool("decart_enable_override")
    decart_model = _form_str("decart_model", "lucy_2_rt")

    _validate_profile_inputs(gender=gender, height_cm=height_cm, weight_kg=weight_kg)

    config = _RealtimeSessionConfig(
        gender=gender,
        height_cm=height_cm,
        weight_kg=weight_kg,
        enable_debug=enable_debug,
        request_decart=request_decart,
        decart_enable_override=decart_enable_override,
        decart_model=decart_model,
    )

    session_id = uuid.uuid4().hex
    telemetry_trace_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    now_kst = now.astimezone(KST)
    session_log_name = f"realtime_{now_kst:%Y%m%d_%H%M%S}_{session_id[:8]}_KST.jsonl"
    session_log_path = pipeline.store.realtime_dir / session_log_name

    decart = _run_async(
        decart_service.create_realtime_session(
            requested=config.request_decart,
            enable_override=config.decart_enable_override,
            model=config.decart_model,
        )
    )
    if not isinstance(decart, DecartSessionInfo):
        decart = DecartSessionInfo.model_validate(decart)

    state = RealtimeSessionState(
        session_id=session_id,
        status="active",
        created_at=now,
        updated_at=now,
        frame_count=0,
        decart=decart,
    )

    runtime = _RealtimeSessionRuntime(
        state=state,
        config=config,
        session_log_path=session_log_path,
        telemetry_trace_id=telemetry_trace_id,
    )
    with _realtime_lock:
        _realtime_sessions[session_id] = runtime

    _append_session_log(
        runtime,
        {
            "event": "session_started",
            "session_id": session_id,
            "created_at_utc": now.isoformat(),
            "created_at_kst": now_kst.isoformat(),
            "session_log_path": str(session_log_path),
            "profile": {
                "gender": config.gender,
                "height_cm": config.height_cm,
                "weight_kg": config.weight_kg,
            },
            "config": {
                "gender": config.gender,
                "height_cm": config.height_cm,
                "weight_kg": config.weight_kg,
                "enable_debug": config.enable_debug,
                "request_decart": config.request_decart,
                "decart_model": config.decart_model,
            },
        },
    )

    _emit_telemetry_event(
        event_name="fs.dx.realtime_session_started",
        session_id=session_id,
        request_id=uuid.uuid4().hex,
        trace_id=telemetry_trace_id,
        page="studio",
        payload={
            "gender": config.gender,
            "height_cm": config.height_cm,
            "weight_kg": config.weight_kg,
            "enable_debug": 1 if config.enable_debug else 0,
            "request_decart": 1 if config.request_decart else 0,
            "decart_enabled": 1 if decart.enabled else 0,
            "decart_mode": decart.mode,
            "decart_model": decart.model,
        },
    )

    response = RealtimeStartResponse(
        session=state,
        frame_submit_url=f"/v1/realtime/{session_id}/frame",
        session_status_url=f"/v1/realtime/{session_id}",
        stop_url=f"/v1/realtime/{session_id}/stop",
    )
    return _json_model(response)


@app.route("/v1/realtime/<session_id>/frame", methods=["POST"])
def realtime_frame(session_id: str):
    frame_file = request.files.get("frame_image")
    if frame_file is None:
        raise AppValidationError("frame_image is required", status_code=400)
    frame_bytes = frame_file.read()
    _validate_uploaded_image(frame_filename=frame_file.filename or "frame.jpg", content=frame_bytes, field_name="frame_image")

    view = _form_str("view", "auto").strip().lower()
    if view not in {"auto", "front", "side"}:
        raise AppValidationError("view must be one of: auto, front, side", status_code=400)

    with _realtime_lock:
        runtime = _realtime_sessions.get(session_id)
        if runtime is None or runtime.state.status != "active":
            raise AppValidationError("realtime session not found or inactive", status_code=404)

    if view == "front":
        runtime.last_front_frame = frame_bytes
    elif view == "side":
        runtime.last_side_frame = frame_bytes
    else:
        runtime.last_front_frame = frame_bytes
        runtime.last_side_frame = frame_bytes

    front_bytes = runtime.last_front_frame or frame_bytes
    side_bytes = runtime.last_side_frame or frame_bytes
    now_ts = time.monotonic()
    persist_tick = (now_ts - runtime.last_persist_ts) >= REALTIME_PERSIST_INTERVAL_SEC

    artifacts = pipeline.analyze(
        gender=runtime.config.gender,
        height_cm=runtime.config.height_cm,
        weight_kg=runtime.config.weight_kg,
        front_bytes=front_bytes,
        front_filename=f"front_{frame_file.filename or 'frame.jpg'}",
        side_bytes=side_bytes,
        side_filename=f"side_{frame_file.filename or 'frame.jpg'}",
        enable_debug=runtime.config.enable_debug,
        persist_artifacts=False,
    )

    now = datetime.now(timezone.utc)
    frame_index = runtime.state.frame_count + 1

    latest = RealtimeAnalysisSummary(
        request_id=artifacts.request_id,
        frame_index=frame_index,
        body_shape=artifacts.body_shape,
        face_shape=artifacts.face_shape,
        emotion=artifacts.emotion,
        quality_flags=artifacts.quality_flags,
        metrics=artifacts.metrics,
        processed_at=now,
    )

    with _realtime_lock:
        runtime.state.frame_count = frame_index
        runtime.state.updated_at = now
        runtime.state.latest = latest
        state_copy = runtime.state.model_copy(deep=True)

    if persist_tick:
        _append_session_log(
            runtime,
            {
                "event": "tick",
                "session_id": session_id,
                "frame_index": frame_index,
                "request_id": artifacts.request_id,
                "profile": {
                    "gender": runtime.config.gender,
                    "height_cm": runtime.config.height_cm,
                    "weight_kg": runtime.config.weight_kg,
                },
                "processed_at_utc": now.isoformat(),
                "processed_at_kst": now.astimezone(KST).isoformat(),
                "body_shape": artifacts.body_shape.model_dump(mode="json"),
                "face_shape": artifacts.face_shape.model_dump(mode="json"),
                "emotion": artifacts.emotion.model_dump(mode="json"),
                "quality_flags": artifacts.quality_flags,
                "metrics": artifacts.metrics,
            },
        )
        runtime.last_persist_ts = now_ts
        _emit_telemetry_event(
            event_name="fs.dx.realtime_frame_processed",
            session_id=session_id,
            request_id=artifacts.request_id,
            trace_id=runtime.telemetry_trace_id or str(uuid.uuid4()),
            page="studio",
            payload=_build_realtime_metrics_payload(
                artifacts=artifacts,
                frame_index=frame_index,
                view=view,
                decart_enabled=bool(runtime.state.decart.enabled),
            ),
        )

    response = RealtimeFrameResponse(session=state_copy, latest=latest)
    return _json_model(response)


@app.route("/v1/realtime/<session_id>", methods=["GET"])
def realtime_status(session_id: str):
    with _realtime_lock:
        runtime = _realtime_sessions.get(session_id)
        if runtime is None:
            raise AppValidationError("realtime session not found", status_code=404)
        state_copy = runtime.state.model_copy(deep=True)
    return _json_model(state_copy)


@app.route("/v1/realtime/<session_id>/stop", methods=["POST"])
def realtime_stop(session_id: str):
    reason = _form_str("reason", "client_stopped")
    with _realtime_lock:
        runtime = _realtime_sessions.get(session_id)
        if runtime is None:
            raise AppValidationError("realtime session not found", status_code=404)
        runtime.state.status = "stopped"
        runtime.state.stop_reason = reason
        runtime.state.updated_at = datetime.now(timezone.utc)
        state_copy = runtime.state.model_copy(deep=True)

    _append_session_log(
        runtime,
        {
            "event": "session_stopped",
            "session_id": session_id,
            "reason": reason,
            "stopped_at_utc": state_copy.updated_at.isoformat(),
            "stopped_at_kst": state_copy.updated_at.astimezone(KST).isoformat(),
            "frame_count": state_copy.frame_count,
        },
    )
    _emit_telemetry_event(
        event_name="fs.dx.realtime_session_stopped",
        session_id=session_id,
        request_id=uuid.uuid4().hex,
        trace_id=runtime.telemetry_trace_id or str(uuid.uuid4()),
        page="studio",
        payload={
            "reason": reason,
            "frame_count": state_copy.frame_count,
            "session_duration_sec": round(
                max(0.0, (state_copy.updated_at - state_copy.created_at).total_seconds()),
                3,
            ),
            "decart_enabled": 1 if state_copy.decart.enabled else 0,
        },
    )
    response = RealtimeStopResponse(session=state_copy)
    return _json_model(response)


@app.route("/artifacts/<path:filename>", methods=["GET"])
def artifacts_static(filename: str):
    if artifact_store.backend != "local":
        raise AppValidationError("artifacts route is available only in local storage mode", status_code=404)
    return send_from_directory(str(settings.storage_root), filename)


@app.route("/ui", methods=["GET"])
def ui_index_redirect():
    return redirect("/ui/", code=302)


@app.route("/ui/", methods=["GET"])
def ui_index():
    if not web_dir.exists():
        raise AppValidationError("ui directory not found", status_code=404)
    return send_from_directory(str(web_dir), "index.html")


@app.route("/ui/<path:filename>", methods=["GET"])
def ui_static(filename: str):
    if not web_dir.exists():
        raise AppValidationError("ui directory not found", status_code=404)
    return send_from_directory(str(web_dir), filename)


def _assistant_success_response(
    data: dict[str, Any],
    *,
    request_id: str,
    trace_id: str | None = None,
    session_id: str | None = None,
    source: str,
    intent: str,
    latency_ms: int,
    status_code: int = 200,
):
    return (
        jsonify(
            {
                "ok": True,
                "data": data,
                "error": None,
                "meta": {
                    "request_id": request_id,
                    "trace_id": trace_id,
                    "session_id": session_id,
                    "source": source,
                    "intent": intent,
                    "latency_ms": latency_ms,
                },
            }
        ),
        status_code,
    )


def _assistant_error_response(
    *,
    code: str,
    message: str,
    request_id: str,
    intent: str,
    status_code: int,
    retryable: bool,
    latency_ms: int,
    session_id: str | None = None,
    trace_id: str | None = None,
    source: str = "bff",
    details: dict[str, Any] | None = None,
):
    return (
        jsonify(
            {
                "ok": False,
                "data": None,
                "error": {
                    "code": code,
                    "message": message,
                    "retryable": retryable,
                    "details": details or {},
                },
                "meta": {
                    "request_id": request_id,
                    "trace_id": trace_id,
                    "session_id": session_id,
                    "source": source,
                    "intent": intent,
                    "latency_ms": latency_ms,
                },
            }
        ),
        status_code,
    )


def _emit_telemetry_event(
    *,
    event_name: str,
    session_id: str,
    payload: dict[str, Any],
    request_id: str | None = None,
    trace_id: str | None = None,
    anonymous_id: str | None = None,
    locale: str | None = None,
    language: str | None = None,
    page: str | None = None,
    selected_product_code: str | None = None,
) -> bool:
    try:
        telemetry_gateway.collect_event(
            event_name=event_name,
            session_id=session_id,
            payload=payload,
            request_id=request_id,
            trace_id=trace_id,
            anonymous_id=anonymous_id,
            locale=locale,
            language=language,
            page=page,
            selected_product_code=selected_product_code,
        )
        return True
    except TelemetryServiceError:
        return False


def _build_blob_metadata(
    *,
    request_id: str | None = None,
    trace_id: str | None = None,
    session_id: str | None = None,
    anonymous_id: str | None = None,
    locale: str | None = None,
    language: str | None = None,
    page: str | None = None,
    selected_product_code: str | None = None,
    asset_type: str | None = None,
    stage: str | None = None,
) -> dict[str, str]:
    metadata: dict[str, str] = {}
    candidates = {
        "request_id": request_id,
        "trace_id": trace_id,
        "session_id": session_id,
        "anonymous_id": anonymous_id,
        "locale": locale,
        "language": language,
        "page": page,
        "selected_product_code": selected_product_code,
        "asset_type": asset_type,
        "stage": stage,
        "platform": "web",
    }
    for key, value in candidates.items():
        cleaned = str(value or "").strip()
        if cleaned and cleaned.isascii():
            metadata[key] = cleaned[:256]
    return metadata


def _build_realtime_metrics_payload(
    *,
    artifacts,
    frame_index: int,
    view: str,
    decart_enabled: bool,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "frame_index": frame_index,
        "view": view,
        "quality_flag_count": len(artifacts.quality_flags),
        "has_quality_issue": 1 if artifacts.quality_flags else 0,
        "decart_enabled": 1 if decart_enabled else 0,
        "body_shape_top1": artifacts.body_shape.top1,
        "face_shape_top1": artifacts.face_shape.top1,
        "emotion_top1": artifacts.emotion.top1,
        "emotion_confidence": float(artifacts.emotion.confidence),
    }
    for key, value in artifacts.metrics.items():
        if isinstance(value, (int, float)):
            payload[key] = float(value)
    return payload


def _elapsed_ms(started: float, upstream_latency_ms: Any | None = None) -> int:
    local_latency = int(round((time.perf_counter() - started) * 1000))
    try:
        upstream_latency = int(upstream_latency_ms)
    except Exception:
        upstream_latency = 0
    return max(local_latency, upstream_latency)


def _assistant_should_fallback(exc: AssistantServiceError) -> bool:
    if exc.code in {"assistant_not_configured", "assistant_timeout", "assistant_unreachable"}:
        return True
    if exc.upstream_status is not None and exc.upstream_status >= 500:
        return True
    return exc.retryable


def _load_catalog_item_safe(query: str) -> dict[str, Any] | None:
    raw = str(query or "").strip()
    if not raw:
        return None
    try:
        items = _load_product_catalog_items()
    except AppValidationError:
        return None
    return _find_catalog_item(items, raw)


def _build_assistant_chat_message(
    *,
    message: str,
    page: str,
    selected_product: dict[str, Any] | None,
    context: dict[str, Any],
) -> str:
    lines = ["Fitting Space assistant context:"]
    if page:
        lines.append(f"- current_page: {page}")
    if selected_product is not None:
        lines.append(f"- selected_product_code: {selected_product.get('code')}")
        lines.append(f"- selected_product_name: {selected_product.get('name')}")
        category = str(selected_product.get("category") or "").strip()
        if category:
            lines.append(f"- selected_product_category: {category}")

    context_bits: list[str] = []
    for key in ("gender", "body_shape", "emotion", "current_category", "current_query", "season", "occasion"):
        value = str(context.get(key) or "").strip()
        if value:
            context_bits.append(f"{key}={value}")
    if context_bits:
        lines.append(f"- context: {'; '.join(context_bits)}")

    lines.append("")
    lines.append(f"User request: {message}")
    return "\n".join(lines)


def _build_assistant_recommend_query(
    *,
    raw_query: str,
    mode: str,
    selected_product: dict[str, Any] | None,
    context: dict[str, Any],
) -> str:
    query = str(raw_query or "").strip()
    if query:
        return query

    if selected_product is not None:
        name = str(selected_product.get("name") or selected_product.get("code") or "the selected product").strip()
        if mode == "outfit":
            return f"Find similar outfit recommendations around {name}"
        return f"Recommend products related to {name}"

    category = _normalize_assistant_category(context.get("category"))
    if category:
        if mode == "outfit":
            return f"Recommend outfit combinations for {category} browsing"
        return f"Recommend versatile {category} products"

    if mode == "outfit":
        return "Recommend versatile outfit combinations"
    return "Recommend versatile products"


def _build_assistant_recommend_filters(
    *,
    context: dict[str, Any],
    selected_product: dict[str, Any] | None,
    mode: str,
) -> dict[str, str]:
    filters: dict[str, str] = {}

    gender = _normalize_assistant_gender(context.get("gender"))
    if gender:
        filters["gender"] = gender

    season = _normalize_assistant_season(context.get("season"))
    if season:
        filters["season"] = season

    occasion = _normalize_assistant_occasion(context.get("occasion"))
    if occasion:
        filters["occasion"] = occasion

    if mode != "outfit":
        category = _normalize_assistant_category(context.get("category"))
        if not category and selected_product is not None:
            category = _normalize_assistant_category(selected_product.get("category"))
        if category:
            filters["category"] = category

    return filters


def _build_assistant_orchestrate_context(
    *,
    context: dict[str, Any],
    selected_product: dict[str, Any] | None,
) -> dict[str, str]:
    orchestrate_context: dict[str, str] = {}

    gender = _normalize_assistant_gender(context.get("gender"))
    if gender:
        orchestrate_context["gender"] = gender

    season = _normalize_assistant_season(context.get("season"))
    if season:
        orchestrate_context["season"] = season

    occasion = _normalize_assistant_occasion(context.get("occasion"))
    if occasion:
        orchestrate_context["occasion"] = occasion

    category = _normalize_assistant_category(context.get("category"))
    if not category and selected_product is not None:
        category = _normalize_assistant_category(selected_product.get("category"))
    if category:
        orchestrate_context["category"] = category

    return orchestrate_context


def _build_assistant_orchestrate_images(raw_images: Any) -> dict[str, str]:
    if not isinstance(raw_images, dict):
        return {}

    clean_images: dict[str, str] = {}
    for key in ("user_outfit", "product", "tryon"):
        value = str(raw_images.get(key) or "").strip()
        if not value:
            continue
        if not value.lower().startswith(("http://", "https://")):
            continue
        clean_images[key] = value
    return clean_images


def _build_assistant_style_images(
    *,
    raw_images: dict[str, Any],
    selected_product: dict[str, Any] | None,
) -> dict[str, str]:
    user_outfit_asset_id = str(raw_images.get("user_outfit_asset_id") or "").strip()
    user_outfit_url = str(raw_images.get("user_outfit_url") or "").strip()

    resolved_user_outfit = ""
    if user_outfit_asset_id:
        asset = _get_assistant_uploaded_asset(user_outfit_asset_id)
        if asset is None:
            raise AppValidationError("style image asset not found", status_code=404)
        resolved_user_outfit = _assistant_asset_external_url(asset)
    elif user_outfit_url:
        resolved_user_outfit = _assistant_absolute_url(user_outfit_url)

    if not resolved_user_outfit.lower().startswith(("http://", "https://")):
        raise AppValidationError("images.user_outfit_asset_id or images.user_outfit_url is required", status_code=400)

    images: dict[str, str] = {"user_outfit": resolved_user_outfit}

    product_url = str(raw_images.get("product_url") or "").strip()
    if not product_url and selected_product is not None:
        product_url = str(selected_product.get("reference_image_url") or "").strip()
    if product_url:
        resolved_product_url = _assistant_absolute_url(product_url)
        if resolved_product_url.lower().startswith(("http://", "https://")):
            images["product"] = resolved_product_url

    tryon_url = str(raw_images.get("tryon_url") or "").strip()
    if tryon_url:
        resolved_tryon_url = _assistant_absolute_url(tryon_url)
        if resolved_tryon_url.lower().startswith(("http://", "https://")):
            images["tryon"] = resolved_tryon_url

    return images


def _assistant_absolute_url(raw_value: str) -> str:
    value = str(raw_value or "").strip()
    if not value:
        return ""
    if value.lower().startswith(("http://", "https://")):
        return value
    if value.startswith("/"):
        return urllib.parse.urljoin(request.url_root, value.lstrip("/"))
    if re.match(r"^[a-zA-Z0-9._-]+(?:/[a-zA-Z0-9._/-]+)?$", value):
        return urllib.parse.urljoin(request.url_root, value)
    return ""


def _get_assistant_uploaded_asset(asset_id: str) -> _AssistantUploadedAsset | None:
    key = str(asset_id or "").strip()
    if not key:
        return None
    with _assistant_uploads_lock:
        return _assistant_uploaded_assets.get(key)


def _assistant_asset_preview_url(asset_id: str) -> str:
    return f"/v1/assistant/assets/{urllib.parse.quote(str(asset_id or '').strip())}"


def _assistant_asset_external_url(asset: _AssistantUploadedAsset) -> str:
    if asset.external_url:
        return asset.external_url
    return _assistant_absolute_url(_assistant_asset_preview_url(asset.asset_id))


def _store_assistant_uploaded_asset(
    *,
    filename: str,
    content: bytes,
    mime_type: str,
    metadata: dict[str, str] | None = None,
) -> _AssistantUploadedAsset:
    try:
        with Image.open(BytesIO(content)) as image:
            width, height = image.size
            image_format = str(image.format or "").strip().lower()
    except Exception as exc:  # noqa: BLE001
        raise AppValidationError(f"invalid image file: {exc}", status_code=400) from exc

    asset_id = f"assistant_img_{uuid.uuid4().hex}"
    suffix = Path(str(filename or "style-image.jpg")).suffix.lower()
    if suffix not in IMAGE_EXTENSIONS:
        suffix = f".{image_format}" if image_format in {"jpg", "jpeg", "png", "webp", "bmp"} else ".jpg"

    normalized_mime_type = str(mime_type or "").strip() or Image.MIME.get(image_format.upper(), "image/jpeg")
    created_at = datetime.now(timezone.utc)

    asset = _AssistantUploadedAsset(
        asset_id=asset_id,
        filename=f"{asset_id}{suffix}",
        mime_type=normalized_mime_type,
        width=int(width or 0),
        height=int(height or 0),
        created_at=created_at,
    )

    if artifact_store.backend == "blob":
        blob_name = f"{ASSISTANT_STYLE_UPLOAD_PREFIX}/{asset.filename}"
        saved_blob_name = artifact_store.save_blob_bytes(
            blob_name,
            content,
            content_type=asset.mime_type,
            metadata=metadata,
        )
        if not saved_blob_name:
            raise AppValidationError("style image upload failed", status_code=502)
        asset.blob_name = saved_blob_name
        asset.external_url = _build_assistant_blob_public_url(saved_blob_name)
    else:
        uploads_dir = settings.storage_root / "assistant_uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        local_path = (uploads_dir / asset.filename).resolve()
        local_path.write_bytes(content)
        asset.local_path = local_path

    with _assistant_uploads_lock:
        _assistant_uploaded_assets[asset.asset_id] = asset

    return asset


def _build_assistant_blob_public_url(blob_name: str) -> str | None:
    normalized_name = str(blob_name or "").strip().lstrip("/")
    if not normalized_name:
        return None
    return artifact_store.build_blob_read_url(normalized_name)


def _normalize_assistant_gender(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"male", "female", "unisex"}:
        return raw
    return ""


def _normalize_assistant_category(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"upper", "bottom", "overall"}:
        return raw
    return ""


def _normalize_assistant_season(value: Any) -> str:
    raw = str(value or "").strip().lower()
    alias_map = {
        "spring": "봄",
        "summer": "여름",
        "fall": "가을",
        "autumn": "가을",
        "winter": "겨울",
        "all-season": "사계절",
        "all season": "사계절",
        "all_season": "사계절",
        "봄": "봄",
        "여름": "여름",
        "가을": "가을",
        "겨울": "겨울",
        "사계절": "사계절",
    }
    return alias_map.get(raw, "")


def _normalize_assistant_occasion(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"office", "daily", "date", "formal", "festival", "vacation"}:
        return raw
    return ""


def _catalog_item_to_assistant_recommendation(item: dict[str, Any], *, rank: int, reason: str) -> dict[str, Any]:
    return {
        "rank": int(rank),
        "product_code": str(item.get("code") or "").strip(),
        "name": str(item.get("name") or item.get("code") or "Product").strip(),
        "summary": str(item.get("summary") or "").strip(),
        "thumbnail_url": str(item.get("thumbnail_url") or item.get("reference_image_url") or "").strip(),
        "reason": str(reason or "AI recommendation based on your query.").strip(),
    }


def _assistant_reason_text(raw: dict[str, Any]) -> str:
    tags = raw.get("style_tags")
    if isinstance(tags, list):
        clean_tags = [str(tag).strip() for tag in tags if str(tag or "").strip()]
        if clean_tags:
            return f"Style tags: {', '.join(clean_tags[:3])}"
    return "AI recommendation based on your query."


def _map_assistant_product_result(raw: dict[str, Any], *, rank: int) -> dict[str, Any] | None:
    product_id = str(raw.get("product_id") or "").strip()
    if not product_id:
        return None
    item = _load_catalog_item_safe(product_id)
    if item is None:
        return None
    return _catalog_item_to_assistant_recommendation(item, rank=rank, reason=_assistant_reason_text(raw))


def _map_assistant_recommendation_payload(
    *,
    upstream_payload: dict[str, Any],
    selected_product_code: str,
    top_k: int,
) -> dict[str, Any]:
    mode = str(upstream_payload.get("mode") or "single").strip().lower() or "single"
    seen_codes: set[str] = set()
    selected_code = str(selected_product_code or "").strip()
    recommendations: list[dict[str, Any]] = []
    coordinate_sets: list[dict[str, Any]] = []

    def add_recommendation(raw_item: dict[str, Any]) -> None:
        mapped = _map_assistant_product_result(raw_item, rank=len(recommendations) + 1)
        if mapped is None:
            return
        product_code = mapped["product_code"]
        if not product_code or product_code == selected_code or product_code in seen_codes:
            return
        seen_codes.add(product_code)
        recommendations.append(mapped)

    if mode == "outfit":
        for raw_set in upstream_payload.get("coordinate_sets") or []:
            mapped_codes: list[str] = []
            for key in ("upper", "bottom", "overall"):
                raw_item = raw_set.get(key)
                if not isinstance(raw_item, dict):
                    continue
                mapped = _map_assistant_product_result(raw_item, rank=len(recommendations) + 1)
                if mapped is None:
                    continue
                product_code = mapped["product_code"]
                if product_code and product_code != selected_code:
                    mapped_codes.append(product_code)
                if product_code and product_code not in seen_codes and product_code != selected_code and len(recommendations) < top_k:
                    seen_codes.add(product_code)
                    recommendations.append(mapped)
            if mapped_codes:
                coordinate_sets.append(
                    {
                        "rank": int(raw_set.get("rank") or len(coordinate_sets) + 1),
                        "items": mapped_codes,
                        "reason_tags": [str(tag).strip() for tag in raw_set.get("reason_tags") or [] if str(tag).strip()],
                    }
                )
            if len(coordinate_sets) >= top_k:
                break
    else:
        for raw_item in upstream_payload.get("results") or []:
            if not isinstance(raw_item, dict):
                continue
            add_recommendation(raw_item)
            if len(recommendations) >= top_k:
                break

    return {
        "query": str(upstream_payload.get("query") or "").strip(),
        "mode": mode,
        "reply": "추천 결과를 준비했습니다." if recommendations else "",
        "recommendations": recommendations[:top_k],
        "coordinate_sets": coordinate_sets[:top_k],
        "fallback": False,
    }


def _map_assistant_style_payload(style_payload: dict[str, Any]) -> dict[str, Any]:
    review = {
        "style_score": style_payload.get("style_score"),
        "one_line": str(style_payload.get("one_line") or "").strip(),
        "strengths": [str(item).strip() for item in style_payload.get("strengths") or [] if str(item).strip()],
        "cautions": [str(item).strip() for item in style_payload.get("cautions") or [] if str(item).strip()],
    }

    tpo_payload = style_payload.get("tpo") if isinstance(style_payload.get("tpo"), dict) else {}
    tpo = {
        "primary": _map_assistant_tpo_bucket(tpo_payload.get("primary")),
        "secondary": _map_assistant_tpo_bucket(tpo_payload.get("secondary")),
        "avoid": _map_assistant_tpo_bucket(tpo_payload.get("avoid")),
    }

    minimal_change_payload = style_payload.get("minimal_change") if isinstance(style_payload.get("minimal_change"), dict) else {}
    minimal_change: dict[str, Any] | None = None
    product_id = str(minimal_change_payload.get("product_id") or "").strip()
    if product_id:
        catalog_item = _load_catalog_item_safe(product_id)
        minimal_change = {
            "action": str(minimal_change_payload.get("action") or "").strip(),
            "reason": str(minimal_change_payload.get("reason") or "").strip(),
            "expected_effect": str(minimal_change_payload.get("expected_effect") or "").strip(),
        }
        if catalog_item is not None:
            mapped_item = _catalog_item_to_assistant_recommendation(catalog_item, rank=1, reason=minimal_change["reason"])
            minimal_change.update(
                {
                    "product_code": mapped_item["product_code"],
                    "name": mapped_item["name"],
                    "summary": mapped_item["summary"],
                    "thumbnail_url": mapped_item["thumbnail_url"],
                }
            )
    elif any(str(minimal_change_payload.get(key) or "").strip() for key in ("action", "reason", "expected_effect")):
        minimal_change = {
            "action": str(minimal_change_payload.get("action") or "").strip(),
            "reason": str(minimal_change_payload.get("reason") or "").strip(),
            "expected_effect": str(minimal_change_payload.get("expected_effect") or "").strip(),
        }

    return {
        "review": review,
        "tpo": tpo,
        "minimal_change": minimal_change,
    }


def _map_assistant_tpo_bucket(raw_bucket: Any) -> list[dict[str, str]]:
    if not isinstance(raw_bucket, list):
        return []
    bucket: list[dict[str, str]] = []
    for item in raw_bucket:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip().lower()
        reason = str(item.get("reason") or "").strip()
        if not label or not reason:
            continue
        bucket.append({"label": label, "reason": reason})
    return bucket


def _assistant_orchestrate_ui_actions(intent: str, recommendations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    if recommendations:
        product_code = str(recommendations[0].get("product_code") or "").strip()
        if product_code:
            actions.append(
                {
                    "type": "open_product",
                    "product_code": product_code,
                    "label": "상품 보기",
                }
            )
    if intent in {"recommend", "hybrid"}:
        actions.append({"type": "refresh_recommendations", "label": "추천 다시 보기"})
    return actions


def _map_assistant_orchestrate_payload(
    *,
    upstream_payload: dict[str, Any],
    selected_product_code: str,
    top_k: int,
    session_id: str,
) -> dict[str, Any]:
    intent = str(upstream_payload.get("intent") or "chat").strip().lower() or "chat"
    data = upstream_payload.get("data") if isinstance(upstream_payload.get("data"), dict) else {}

    if intent == "recommend":
        mapped_recommendation = _map_assistant_recommendation_payload(
            upstream_payload=data,
            selected_product_code=selected_product_code,
            top_k=top_k,
        )
        recommendations = mapped_recommendation.get("recommendations") or []
        return {
            "intent": "recommend",
            "reply": str(mapped_recommendation.get("reply") or "추천 결과를 준비했습니다.").strip(),
            "session_id": session_id,
            "recommendations": recommendations,
            "coordinate_sets": mapped_recommendation.get("coordinate_sets") or [],
            "style": None,
            "summary": None,
            "ui_actions": _assistant_orchestrate_ui_actions("recommend", recommendations),
            "fallback": False,
        }

    if intent == "style":
        style = _map_assistant_style_payload(data)
        return {
            "intent": "style",
            "reply": str(style.get("one_line") or "스타일 분석을 완료했습니다.").strip(),
            "session_id": session_id,
            "recommendations": [],
            "coordinate_sets": [],
            "style": style,
            "summary": None,
            "ui_actions": [],
            "fallback": False,
        }

    if intent == "hybrid":
        recommendation_payload = data.get("recommendation") if isinstance(data.get("recommendation"), dict) else {}
        mapped_recommendation = _map_assistant_recommendation_payload(
            upstream_payload=recommendation_payload,
            selected_product_code=selected_product_code,
            top_k=top_k,
        )
        recommendations = mapped_recommendation.get("recommendations") or []
        style_payload = data.get("style") if isinstance(data.get("style"), dict) else {}
        style = _map_assistant_style_payload(style_payload)
        summary_payload = data.get("summary") if isinstance(data.get("summary"), dict) else {}
        reply = str(summary_payload.get("one_line") or style.get("one_line") or mapped_recommendation.get("reply") or "분석과 추천을 완료했습니다.").strip()
        return {
            "intent": "hybrid",
            "reply": reply,
            "session_id": session_id,
            "recommendations": recommendations,
            "coordinate_sets": mapped_recommendation.get("coordinate_sets") or [],
            "style": style,
            "summary": {
                "one_line": reply,
                "next_action": str(summary_payload.get("next_action") or "").strip(),
            },
            "ui_actions": _assistant_orchestrate_ui_actions("hybrid", recommendations),
            "fallback": False,
        }

    reply = str(data.get("reply") or "").strip() or "지금은 답변을 정리하지 못했습니다. 다른 질문으로 다시 시도해보세요."
    return {
        "intent": "chat",
        "reply": reply,
        "session_id": str(data.get("session_id") or session_id).strip() or session_id,
        "recommendations": [],
        "coordinate_sets": [],
        "style": None,
        "summary": None,
        "ui_actions": [],
        "fallback": False,
    }


def _build_assistant_fallback_recommendation_payload(
    *,
    top_k: int,
    mode: str,
    selected_product_code: str,
    context: dict[str, Any],
    query: str,
    fallback_reason: str | None = None,
) -> dict[str, Any]:
    try:
        items = _load_product_catalog_items()
    except AppValidationError:
        items = []

    selected_code = str(selected_product_code or "").strip()
    category_hint = _normalize_assistant_category(context.get("category"))
    candidates: list[dict[str, Any]] = []
    seen_codes: set[str] = set()

    def add_candidate(item: dict[str, Any]) -> None:
        code = str(item.get("code") or "").strip()
        if not code or code == selected_code or code in seen_codes:
            return
        seen_codes.add(code)
        candidates.append(item)

    if category_hint:
        for item in items:
            if _normalize_assistant_category(item.get("category")) == category_hint:
                add_candidate(item)
                if len(candidates) >= top_k:
                    break

    if len(candidates) < top_k:
        for item in items:
            add_candidate(item)
            if len(candidates) >= top_k:
                break

    recommendations = [
        _catalog_item_to_assistant_recommendation(
            item,
            rank=index + 1,
            reason="기본 카탈로그 추천입니다.",
        )
        for index, item in enumerate(candidates[:top_k])
    ]

    return {
        "query": query,
        "mode": mode,
        "reply": fallback_reason or "현재 AI 추천이 지연되고 있어 기본 추천 상품을 보여드립니다.",
        "recommendations": recommendations,
        "coordinate_sets": [],
        "fallback": True,
    }


def _execute_analysis(payload: dict[str, Any]) -> AnalyzeResponse:
    artifacts = pipeline.analyze(
        gender=payload["gender"],
        height_cm=payload["height_cm"],
        weight_kg=payload["weight_kg"],
        front_bytes=payload["front_bytes"],
        front_filename=payload["front_filename"],
        side_bytes=payload["side_bytes"],
        side_filename=payload["side_filename"],
        enable_debug=payload["enable_debug"],
    )

    decart = _run_async(
        decart_service.create_realtime_session(
            requested=payload["request_decart"],
            enable_override=payload["decart_enable_override"],
            model=payload["decart_model"],
        )
    )
    if not isinstance(decart, DecartSessionInfo):
        decart = DecartSessionInfo.model_validate(decart)

    response = AnalyzeResponse(
        request_id=artifacts.request_id,
        body_shape=artifacts.body_shape,
        face_shape=artifacts.face_shape,
        emotion=artifacts.emotion,
        quality_flags=artifacts.quality_flags,
        metrics=artifacts.metrics,
        debug=artifacts.debug,
        decart=decart,
    )
    _attach_debug_urls(response)
    return response


def _read_analyze_input() -> dict[str, Any]:
    gender = _form_str_required("gender").strip().lower()
    height_cm = _form_float_required("height_cm")
    weight_kg = _form_float_required("weight_kg")
    enable_debug = _form_bool("enable_debug", True)
    request_decart = _form_bool("request_decart", False)
    decart_enable_override = _form_optional_bool("decart_enable_override")
    decart_model = _form_str("decart_model", "lucy_2_rt")
    _validate_profile_inputs(gender=gender, height_cm=height_cm, weight_kg=weight_kg)

    front = request.files.get("front_image")
    side = request.files.get("side_image")
    if front is None:
        raise AppValidationError("front_image is required", status_code=400)
    if side is None:
        raise AppValidationError("side_image is required", status_code=400)

    front_bytes = front.read()
    side_bytes = side.read()
    front_filename = front.filename or "front.jpg"
    side_filename = side.filename or "side.jpg"
    _validate_uploaded_image(frame_filename=front_filename, content=front_bytes, field_name="front_image")
    _validate_uploaded_image(frame_filename=side_filename, content=side_bytes, field_name="side_image")

    return {
        "gender": gender,
        "height_cm": height_cm,
        "weight_kg": weight_kg,
        "front_bytes": front_bytes,
        "side_bytes": side_bytes,
        "front_filename": front_filename,
        "side_filename": side_filename,
        "enable_debug": enable_debug,
        "request_decart": request_decart,
        "decart_enable_override": decart_enable_override,
        "decart_model": decart_model,
    }


def _append_session_log(runtime: _RealtimeSessionRuntime, payload: dict[str, object]) -> None:
    log_path = runtime.session_log_path
    if log_path is None:
        return
    try:
        pipeline.store.append_jsonl(log_path, payload)
    except Exception:
        return


def _attach_debug_urls(response: AnalyzeResponse) -> None:
    response.debug.log_url = artifact_store.to_artifact_url(response.debug.log_path)
    response.debug.front_overlay_url = artifact_store.to_artifact_url(response.debug.front_overlay_path)
    response.debug.side_overlay_url = artifact_store.to_artifact_url(response.debug.side_overlay_path)
    response.debug.face_overlay_url = artifact_store.to_artifact_url(response.debug.face_overlay_path)


def _load_product_catalog_items() -> list[dict[str, Any]]:
    payload = artifact_store.load_json(PRODUCT_CATALOG_RELATIVE_PATH)
    if payload is None:
        raise AppValidationError(
            "product catalog not found. expected path: runtime/catalog/products.json (or blob runtime/catalog/products.json)",
            status_code=404,
        )

    if isinstance(payload, dict):
        raw_items = payload.get("items") or payload.get("products") or []
    elif isinstance(payload, list):
        raw_items = payload
    else:
        raw_items = []

    items: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code", "")).strip()
        if not code:
            continue
        normalized = dict(item)
        normalized["code"] = code
        items.append(normalized)

    if not items:
        raise AppValidationError("product catalog is empty", status_code=404)
    return items


def _find_catalog_item(items: list[dict[str, Any]], query: str) -> dict[str, Any] | None:
    normalized_query = _normalize_product_token(query)
    if not normalized_query:
        return None

    for item in items:
        if normalized_query in _catalog_item_search_tokens(item):
            return item
    return None


def _catalog_item_search_tokens(item: dict[str, Any]) -> set[str]:
    tokens: set[str] = set()

    def add(raw: Any) -> None:
        normalized = _normalize_product_token(raw)
        if normalized:
            tokens.add(normalized)

    add(item.get("code"))
    add(item.get("name"))

    aliases = item.get("aliases")
    if isinstance(aliases, list):
        for alias in aliases:
            add(alias)

    return tokens


def _normalize_product_token(value: Any) -> str:
    raw = str(value or "").strip().casefold()
    if not raw:
        return ""
    return "".join(ch for ch in raw if ch.isalnum())


def _build_capture_filename(original_filename: str, *, product_code: str, session_id: str) -> str:
    suffix = Path(str(original_filename or "capture.jpg")).suffix.lower()
    if suffix not in IMAGE_EXTENSIONS:
        suffix = ".jpg"

    timestamp = datetime.now(KST).strftime("%Y%m%d_%H%M%S")
    product_token = re.sub(r"[^a-zA-Z0-9_-]+", "-", product_code.strip())[:40].strip("-")
    session_token = re.sub(r"[^a-zA-Z0-9_-]+", "-", session_id.strip())[:16].strip("-")
    parts = ["capture", timestamp]
    if product_token:
        parts.append(product_token)
    if session_token:
        parts.append(session_token)
    parts.append(uuid.uuid4().hex[:8])
    return "_".join(parts) + suffix


def _expand_catalog_item_images(item: dict[str, Any]) -> dict[str, Any]:
    expanded = dict(item)
    expanded["all_images"] = _merge_unique_urls(
        expanded.get("all_images") or [],
        expanded.get("look_images") or [],
        expanded.get("product_images") or [],
    )

    code = str(expanded.get("code") or "").strip()
    seed_url = _pick_catalog_seed_image_url(expanded)
    if not code or not seed_url:
        return expanded

    try:
        blob_urls = _list_blob_image_urls(seed_url, prefix=f"{code}/")
    except Exception:
        return expanded

    if not blob_urls:
        return expanded

    look_images = [url for url in blob_urls if _blob_image_kind(url) == "look"]
    product_images = [url for url in blob_urls if _blob_image_kind(url) == "product"]

    expanded["all_images"] = blob_urls
    if look_images:
        expanded["look_images"] = look_images
    if product_images:
        expanded["product_images"] = product_images

    reference_image = _pick_reference_image_url(expanded.get("product_images") or [])
    if reference_image:
        expanded["reference_image_url"] = reference_image

    if expanded.get("thumbnail_url") in {None, ""}:
        expanded["thumbnail_url"] = (
            (expanded.get("look_images") or [None])[0]
            or (expanded.get("product_images") or [None])[0]
            or (expanded.get("all_images") or [None])[0]
        )

    return expanded


def _pick_catalog_seed_image_url(item: dict[str, Any]) -> str:
    candidates = [
        item.get("reference_image_url"),
        item.get("thumbnail_url"),
        *((item.get("product_images") or []) if isinstance(item.get("product_images"), list) else []),
        *((item.get("look_images") or []) if isinstance(item.get("look_images"), list) else []),
    ]
    for candidate in candidates:
        url = str(candidate or "").strip()
        if url.startswith("http://") or url.startswith("https://"):
            return url
    return ""


def _list_blob_image_urls(seed_url: str, *, prefix: str) -> list[str]:
    parsed = urllib.parse.urlparse(seed_url)
    if not parsed.scheme or not parsed.netloc or not parsed.path:
        return []

    path_parts = parsed.path.lstrip("/").split("/", 1)
    if len(path_parts) < 2:
        return []
    container = path_parts[0]

    base_query = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in {"restype", "comp", "prefix", "marker"}
    ]

    blob_names: list[str] = []
    marker = ""
    while True:
        query = list(base_query)
        query.extend([("restype", "container"), ("comp", "list"), ("prefix", prefix)])
        if marker:
            query.append(("marker", marker))

        list_url = f"{parsed.scheme}://{parsed.netloc}/{container}?{urllib.parse.urlencode(query)}"
        request_obj = urllib.request.Request(list_url, headers={"User-Agent": "deploy_single_min/1.0"})
        with urllib.request.urlopen(request_obj, timeout=20.0) as response:
            payload = response.read()

        root = ET.fromstring(payload)
        for blob_name in root.findall(".//Blob/Name"):
            name = str(blob_name.text or "").strip()
            if _is_image_blob_name(name):
                blob_names.append(name)

        marker = str(root.findtext(".//NextMarker") or "").strip()
        if not marker:
            break

    unique_names = sorted(set(blob_names), key=lambda value: value.lower())
    return [
        f"{parsed.scheme}://{parsed.netloc}/{container}/{urllib.parse.quote(name, safe='/')}?{urllib.parse.urlencode(base_query)}"
        for name in unique_names
    ]


def _is_image_blob_name(blob_name: str) -> bool:
    lower = str(blob_name or "").strip().lower()
    return any(lower.endswith(ext) for ext in IMAGE_EXTENSIONS)


def _blob_image_kind(url: str) -> str:
    filename = urllib.parse.urlparse(url).path.rsplit("/", 1)[-1].lower()
    if filename.startswith("look_"):
        return "look"
    if filename.startswith("product_"):
        return "product"
    return "other"


def _pick_reference_image_url(product_images: list[str]) -> str:
    if not product_images:
        return ""
    for url in product_images:
        filename = urllib.parse.urlparse(url).path.rsplit("/", 1)[-1].lower()
        if filename.startswith("product_01."):
            return url
    return product_images[0]


def _merge_unique_urls(*groups: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for raw in group or []:
            url = str(raw or "").strip()
            if not url or url in seen:
                continue
            seen.add(url)
            merged.append(url)
    return merged


def _validate_uploaded_image(*, frame_filename: str, content: bytes, field_name: str) -> None:
    if not content:
        raise AppValidationError(f"{field_name} is empty", status_code=400)
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise AppValidationError(f"{field_name} exceeds {settings.max_upload_mb}MB limit", status_code=400)
    filename = (frame_filename or "").lower()
    if filename.endswith((".heic", ".heif")):
        raise AppValidationError(f"{field_name} format not supported: HEIC/HEIF", status_code=400)


def _validate_profile_inputs(*, gender: str, height_cm: float, weight_kg: float) -> None:
    if gender not in {"male", "female"}:
        raise AppValidationError("gender must be one of: male, female", status_code=400)
    if not (120 <= height_cm <= 230):
        raise AppValidationError("height_cm out of range (120~230)", status_code=400)
    if not (30 <= weight_kg <= 250):
        raise AppValidationError("weight_kg out of range (30~250)", status_code=400)


def _query_int(name: str, default: int, *, minimum: int, maximum: int) -> int:
    raw = request.args.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise AppValidationError(f"{name} must be integer", status_code=400) from exc
    return max(minimum, min(maximum, value))


def _form_str(name: str, default: str) -> str:
    raw = request.form.get(name)
    if raw is None:
        return default
    return str(raw)


def _form_str_required(name: str) -> str:
    raw = request.form.get(name)
    if raw is None or not str(raw).strip():
        raise AppValidationError(f"{name} is required", status_code=400)
    return str(raw)


def _form_float_required(name: str) -> float:
    raw = request.form.get(name)
    if raw is None or not str(raw).strip():
        raise AppValidationError(f"{name} is required", status_code=400)
    try:
        return float(str(raw).strip())
    except ValueError as exc:
        raise AppValidationError(f"{name} must be numeric", status_code=400) from exc


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    return default


def _form_bool(name: str, default: bool) -> bool:
    return _parse_bool(request.form.get(name), default)


def _form_optional_bool(name: str) -> bool | None:
    raw = request.form.get(name)
    if raw is None:
        return None
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    return None


def _run_async(coro):
    return asyncio.run(coro)


def _json_model(model: Any):
    if hasattr(model, "model_dump"):
        return jsonify(model.model_dump(mode="json"))
    return jsonify(model)
