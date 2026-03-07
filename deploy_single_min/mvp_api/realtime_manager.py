from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mvp_api.decart_service import DecartService
from mvp_api.pipeline import AnalysisPipeline
from mvp_api.schemas import (
    AnalyzeResponse,
    RealtimeAnalysisSummary,
    RealtimeFrameResponse,
    RealtimeSessionState,
    RealtimeStartResponse,
    RealtimeStopResponse,
)

REALTIME_PERSIST_INTERVAL_SEC = 1.0
KST = timezone(timedelta(hours=9), name="KST")


@dataclass
class RealtimeSessionConfig:
    gender: str
    height_cm: float
    weight_kg: float
    enable_debug: bool
    request_decart: bool
    decart_enable_override: bool | None
    decart_model: str


@dataclass
class _SessionRuntime:
    state: RealtimeSessionState
    config: RealtimeSessionConfig
    last_front_frame: bytes | None = None
    last_side_frame: bytes | None = None
    last_persist_ts: float = 0.0
    session_log_path: Path | None = None


class RealtimeAnalysisManager:
    def __init__(self, *, pipeline: AnalysisPipeline, decart_service: DecartService) -> None:
        self.pipeline = pipeline
        self.decart_service = decart_service
        self._sessions: dict[str, _SessionRuntime] = {}
        self._lock = asyncio.Lock()
        self._pipeline_lock = asyncio.Lock()

    async def start_session(self, config: RealtimeSessionConfig) -> RealtimeStartResponse:
        session_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc)
        now_kst = now.astimezone(KST)
        session_log_name = f"realtime_{now_kst:%Y%m%d_%H%M%S}_{session_id[:8]}_KST.jsonl"
        session_log_path = self.pipeline.store.realtime_dir / session_log_name

        decart = await self.decart_service.create_realtime_session(
            requested=config.request_decart,
            enable_override=config.decart_enable_override,
            model=config.decart_model,
        )

        state = RealtimeSessionState(
            session_id=session_id,
            status="active",
            created_at=now,
            updated_at=now,
            frame_count=0,
            decart=decart,
        )

        async with self._lock:
            runtime = _SessionRuntime(state=state, config=config, session_log_path=session_log_path)
            self._sessions[session_id] = runtime

        self._append_session_log(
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

        return RealtimeStartResponse(
            session=state,
            frame_submit_url=f"/v1/realtime/{session_id}/frame",
            session_status_url=f"/v1/realtime/{session_id}",
            stop_url=f"/v1/realtime/{session_id}/stop",
        )

    async def submit_frame(
        self,
        *,
        session_id: str,
        frame_bytes: bytes,
        frame_filename: str,
        view: str,
    ) -> RealtimeFrameResponse | None:
        async with self._lock:
            runtime = self._sessions.get(session_id)
            if runtime is None:
                return None
            if runtime.state.status != "active":
                return None

        if view == "front":
            runtime.last_front_frame = frame_bytes
        elif view == "side":
            runtime.last_side_frame = frame_bytes
        else:
            # auto: single camera frame is used for both until dedicated side view arrives.
            runtime.last_front_frame = frame_bytes
            runtime.last_side_frame = frame_bytes

        front_bytes = runtime.last_front_frame or frame_bytes
        side_bytes = runtime.last_side_frame or frame_bytes
        now_ts = time.monotonic()
        persist_tick = (now_ts - runtime.last_persist_ts) >= REALTIME_PERSIST_INTERVAL_SEC

        async with self._pipeline_lock:
            artifacts = await asyncio.to_thread(
                self.pipeline.analyze,
                gender=runtime.config.gender,
                height_cm=runtime.config.height_cm,
                weight_kg=runtime.config.weight_kg,
                front_bytes=front_bytes,
                front_filename=f"front_{frame_filename}",
                side_bytes=side_bytes,
                side_filename=f"side_{frame_filename}",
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

        async with self._lock:
            runtime.state.frame_count = frame_index
            runtime.state.updated_at = now
            runtime.state.latest = latest
            state_copy = runtime.state.model_copy(deep=True)

        if persist_tick:
            self._append_session_log(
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

        return RealtimeFrameResponse(session=state_copy, latest=latest)

    async def get_session(self, session_id: str) -> RealtimeSessionState | None:
        async with self._lock:
            runtime = self._sessions.get(session_id)
            if runtime is None:
                return None
            return runtime.state.model_copy(deep=True)

    async def stop_session(self, session_id: str, reason: str = "client_stopped") -> RealtimeStopResponse | None:
        async with self._lock:
            runtime = self._sessions.get(session_id)
            if runtime is None:
                return None
            runtime.state.status = "stopped"
            runtime.state.stop_reason = reason
            runtime.state.updated_at = datetime.now(timezone.utc)
            state_copy = runtime.state.model_copy(deep=True)

        self._append_session_log(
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
        return RealtimeStopResponse(session=state_copy)

    async def as_analyze_response(self, session_id: str) -> AnalyzeResponse | None:
        async with self._lock:
            runtime = self._sessions.get(session_id)
            if runtime is None or runtime.state.latest is None:
                return None
            latest = runtime.state.latest
            decart = runtime.state.decart

        return AnalyzeResponse(
            request_id=latest.request_id,
            body_shape=latest.body_shape,
            face_shape=latest.face_shape,
            emotion=latest.emotion,
            quality_flags=latest.quality_flags,
            metrics=latest.metrics,
            debug={
                "log_path": None,
                "log_url": None,
                "front_overlay_path": None,
                "front_overlay_url": None,
                "side_overlay_path": None,
                "side_overlay_url": None,
                "face_overlay_path": None,
                "face_overlay_url": None,
            },
            decart=decart,
        )

    def _append_session_log(self, runtime: _SessionRuntime, payload: dict[str, object]) -> None:
        log_path = runtime.session_log_path
        if log_path is None:
            return
        try:
            self.pipeline.store.append_jsonl(log_path, payload)
        except Exception:
            # Do not fail realtime API responses due to logging I/O issues.
            return
