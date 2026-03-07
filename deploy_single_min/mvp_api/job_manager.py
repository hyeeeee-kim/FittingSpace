from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from mvp_api.decart_service import DecartService
from mvp_api.pipeline import AnalysisPipeline
from mvp_api.schemas import (
    AnalyzeInputSummary,
    AnalyzeJobDetailResponse,
    AnalyzeJobListResponse,
    AnalyzeJobStatusResponse,
    AnalyzeResponse,
    AnalyzeSubmitResponse,
)
from mvp_api.storage import ArtifactStore


@dataclass
class AnalyzeJobPayload:
    gender: str
    height_cm: float
    weight_kg: float
    front_bytes: bytes
    front_filename: str
    side_bytes: bytes
    side_filename: str
    enable_debug: bool
    request_decart: bool
    decart_enable_override: bool | None
    decart_model: str

    def summary(self) -> AnalyzeInputSummary:
        return AnalyzeInputSummary(
            gender=self.gender,
            height_cm=self.height_cm,
            weight_kg=self.weight_kg,
            front_filename=self.front_filename,
            side_filename=self.side_filename,
            enable_debug=self.enable_debug,
            request_decart=self.request_decart,
            decart_model=self.decart_model,
        )


class AnalyzeJobManager:
    def __init__(
        self,
        *,
        pipeline: AnalysisPipeline,
        decart_service: DecartService,
        store: ArtifactStore,
        queue_max_size: int,
    ) -> None:
        self.pipeline = pipeline
        self.decart_service = decart_service
        self.store = store
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=queue_max_size)
        self._jobs: dict[str, AnalyzeJobStatusResponse] = {}
        self._payloads: dict[str, AnalyzeJobPayload] = {}
        self._results: dict[str, AnalyzeResponse] = {}
        self._state_lock = asyncio.Lock()
        self._pipeline_lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._worker_task: asyncio.Task[None] | None = None
        self._bootstrap_from_disk()

    async def start(self) -> None:
        if self._worker_task and not self._worker_task.done():
            return
        self._stop_event.clear()
        self._worker_task = asyncio.create_task(self._worker_loop(), name="analyze-job-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass

    async def run_once(self, payload: AnalyzeJobPayload) -> AnalyzeResponse:
        response = await self._execute_payload(payload)
        return response

    async def submit(self, payload: AnalyzeJobPayload) -> AnalyzeSubmitResponse:
        job_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc)
        status = AnalyzeJobStatusResponse(
            job_id=job_id,
            status="queued",
            created_at=now,
            updated_at=now,
            input_summary=payload.summary(),
            result_url=f"/v1/analyze/jobs/{job_id}/result",
        )

        async with self._state_lock:
            if self.queue.full():
                raise RuntimeError("queue_full")
            self._jobs[job_id] = status
            self._payloads[job_id] = payload
            await self.queue.put(job_id)
            self._persist_job(job_id)
            queue_size = self.queue.qsize()

        return AnalyzeSubmitResponse(
            job_id=job_id,
            status="queued",
            status_url=f"/v1/analyze/jobs/{job_id}",
            result_url=f"/v1/analyze/jobs/{job_id}/result",
            queue_size=queue_size,
        )

    async def get_status(self, job_id: str) -> AnalyzeJobStatusResponse | None:
        async with self._state_lock:
            status = self._jobs.get(job_id)
        return status

    async def get_detail(self, job_id: str) -> AnalyzeJobDetailResponse | None:
        async with self._state_lock:
            status = self._jobs.get(job_id)
            result = self._results.get(job_id)
        if status is None:
            return None
        return AnalyzeJobDetailResponse(job=status, result=result)

    async def get_result(self, job_id: str) -> AnalyzeResponse | None:
        async with self._state_lock:
            result = self._results.get(job_id)
            status = self._jobs.get(job_id)
        if result is not None:
            return result
        if status is None:
            return None

        # Fallback for service restart: load sanitized persisted result.
        meta = self.store.load_job_meta(job_id)
        if not meta:
            return None
        stored_result = meta.get("result")
        if stored_result is None:
            return None
        try:
            result = AnalyzeResponse.model_validate(stored_result)
        except Exception:  # noqa: BLE001
            return None

        async with self._state_lock:
            self._results[job_id] = result
        return result

    async def list_jobs(self, limit: int = 20) -> AnalyzeJobListResponse:
        async with self._state_lock:
            jobs = list(self._jobs.values())

        jobs = sorted(jobs, key=lambda item: item.created_at, reverse=True)
        return AnalyzeJobListResponse(jobs=jobs[: max(1, min(limit, 200))])

    async def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                job_id = await asyncio.wait_for(self.queue.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break

            payload: AnalyzeJobPayload | None = None
            async with self._state_lock:
                payload = self._payloads.get(job_id)
                status = self._jobs.get(job_id)
                if status:
                    status.status = "processing"
                    status.updated_at = datetime.now(timezone.utc)
                    self._persist_job(job_id)

            if payload is None:
                self.queue.task_done()
                continue

            try:
                response = await self._execute_payload(payload)
                async with self._state_lock:
                    status = self._jobs.get(job_id)
                    if status:
                        status.status = "completed"
                        status.updated_at = datetime.now(timezone.utc)
                        status.request_id = response.request_id
                    self._results[job_id] = response
                    self._payloads.pop(job_id, None)
                    self._persist_job(job_id)
            except Exception as exc:  # noqa: BLE001
                async with self._state_lock:
                    status = self._jobs.get(job_id)
                    if status:
                        status.status = "failed"
                        status.updated_at = datetime.now(timezone.utc)
                        status.error = str(exc)
                    self._payloads.pop(job_id, None)
                    self._persist_job(job_id)
            finally:
                self.queue.task_done()

    async def _execute_payload(self, payload: AnalyzeJobPayload) -> AnalyzeResponse:
        async with self._pipeline_lock:
            artifacts = await asyncio.to_thread(
                self.pipeline.analyze,
                gender=payload.gender,
                height_cm=payload.height_cm,
                weight_kg=payload.weight_kg,
                front_bytes=payload.front_bytes,
                front_filename=payload.front_filename,
                side_bytes=payload.side_bytes,
                side_filename=payload.side_filename,
                enable_debug=payload.enable_debug,
            )

        decart_info = await self.decart_service.create_realtime_session(
            requested=payload.request_decart,
            enable_override=payload.decart_enable_override,
            model=payload.decart_model,
        )

        response = AnalyzeResponse(
            request_id=artifacts.request_id,
            body_shape=artifacts.body_shape,
            face_shape=artifacts.face_shape,
            emotion=artifacts.emotion,
            quality_flags=artifacts.quality_flags,
            metrics=artifacts.metrics,
            debug=artifacts.debug,
            decart=decart_info,
        )
        self._attach_debug_urls(response)
        return response

    def _attach_debug_urls(self, response: AnalyzeResponse) -> None:
        response.debug.log_url = self.store.to_artifact_url(response.debug.log_path)
        response.debug.front_overlay_url = self.store.to_artifact_url(response.debug.front_overlay_path)
        response.debug.side_overlay_url = self.store.to_artifact_url(response.debug.side_overlay_path)
        response.debug.face_overlay_url = self.store.to_artifact_url(response.debug.face_overlay_path)

    def _persist_job(self, job_id: str) -> None:
        status = self._jobs.get(job_id)
        if status is None:
            return
        result = self._results.get(job_id)

        payload: dict[str, object] = {
            "job": status.model_dump(mode="json"),
            "result": self._sanitize_result(result),
        }
        self.store.save_job_meta(job_id, payload)

    @staticmethod
    def _sanitize_result(result: AnalyzeResponse | None) -> dict[str, object] | None:
        if result is None:
            return None
        data = result.model_dump(mode="json")
        # Session token is short-lived secret, avoid writing to disk.
        decart = data.get("decart")
        if isinstance(decart, dict) and "session_token" in decart:
            decart["session_token"] = None
        return data

    def _bootstrap_from_disk(self) -> None:
        for payload in self.store.list_jobs_meta(limit=200):
            raw_job = payload.get("job")
            if not isinstance(raw_job, dict):
                continue
            try:
                job = AnalyzeJobStatusResponse.model_validate(raw_job)
            except Exception:  # noqa: BLE001
                continue
            self._jobs[job.job_id] = job

