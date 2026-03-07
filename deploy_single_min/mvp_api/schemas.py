from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ClassificationResult(BaseModel):
    top1: str = "미분류"
    top2: str = "미분류"
    confidence: float = 0.0
    margin: float = 0.0
    probs: dict[str, float] = Field(default_factory=dict)
    features: dict[str, float] = Field(default_factory=dict)


class DebugInfo(BaseModel):
    log_path: str | None = None
    log_url: str | None = None
    front_overlay_path: str | None = None
    front_overlay_url: str | None = None
    side_overlay_path: str | None = None
    side_overlay_url: str | None = None
    face_overlay_path: str | None = None
    face_overlay_url: str | None = None


class DecartSessionInfo(BaseModel):
    requested: bool = False
    enabled: bool = False
    mode: str = "off"
    session_token: str | None = None
    reason: str | None = None
    model: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class DecartClientTokenInfo(BaseModel):
    requested: bool = False
    enabled: bool = False
    mode: str = "off"
    client_token: str | None = None
    reason: str | None = None
    model: str | None = None
    expires_at: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class AnalyzeResponse(BaseModel):
    request_id: str
    body_shape: ClassificationResult
    face_shape: ClassificationResult
    emotion: ClassificationResult
    quality_flags: list[str] = Field(default_factory=list)
    metrics: dict[str, float] = Field(default_factory=dict)
    debug: DebugInfo
    decart: DecartSessionInfo


class HealthResponse(BaseModel):
    status: str
    decart_enabled_default: bool
    decart_mock_mode: bool
    storage_root: str
    storage_backend: str
    queue_max_size: int


class RootResponse(BaseModel):
    name: str
    version: str
    ui_url: str
    docs_url: str
    health_url: str
    analyze_sync_url: str
    analyze_submit_url: str
    realtime_start_url: str


class AnalyzeInputSummary(BaseModel):
    gender: str
    height_cm: float
    weight_kg: float
    front_filename: str
    side_filename: str
    enable_debug: bool
    request_decart: bool
    decart_model: str


JobStatus = Literal["queued", "processing", "completed", "failed"]


class AnalyzeJobStatusResponse(BaseModel):
    job_id: str
    status: JobStatus
    created_at: datetime
    updated_at: datetime
    input_summary: AnalyzeInputSummary
    request_id: str | None = None
    error: str | None = None
    result_url: str


class AnalyzeJobDetailResponse(BaseModel):
    job: AnalyzeJobStatusResponse
    result: AnalyzeResponse | None = None


class AnalyzeSubmitResponse(BaseModel):
    job_id: str
    status: JobStatus
    status_url: str
    result_url: str
    queue_size: int


class AnalyzeJobListResponse(BaseModel):
    jobs: list[AnalyzeJobStatusResponse] = Field(default_factory=list)


RealtimeSessionStatus = Literal["active", "stopped"]


class RealtimeAnalysisSummary(BaseModel):
    request_id: str
    frame_index: int
    body_shape: ClassificationResult
    face_shape: ClassificationResult
    emotion: ClassificationResult
    quality_flags: list[str] = Field(default_factory=list)
    metrics: dict[str, float] = Field(default_factory=dict)
    processed_at: datetime


class RealtimeSessionState(BaseModel):
    session_id: str
    status: RealtimeSessionStatus
    created_at: datetime
    updated_at: datetime
    frame_count: int
    decart: DecartSessionInfo
    latest: RealtimeAnalysisSummary | None = None
    stop_reason: str | None = None


class RealtimeStartResponse(BaseModel):
    session: RealtimeSessionState
    frame_submit_url: str
    session_status_url: str
    stop_url: str


class RealtimeFrameResponse(BaseModel):
    session: RealtimeSessionState
    latest: RealtimeAnalysisSummary


class RealtimeStopResponse(BaseModel):
    session: RealtimeSessionState
