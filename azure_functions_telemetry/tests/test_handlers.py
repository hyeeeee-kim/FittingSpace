from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image

from azure_functions_telemetry.shared.config import TelemetrySettings
from azure_functions_telemetry.shared.database import SqlRepository
from azure_functions_telemetry.shared.handlers import TelemetryHandlers, _resolve_timezone


class FakePublisher:
    def __init__(self) -> None:
        self.events = []

    def publish_event(self, event) -> bool:
        self.events.append(event)
        return True


class FakeWebhook:
    def __init__(self) -> None:
        self.payloads = []

    def send(self, payload: dict) -> bool:
        self.payloads.append(payload)
        return True


class FakeBlobMetadataService:
    def __init__(
        self,
        metadata: dict[str, str] | None = None,
        *,
        content_type: str = "image/png",
        byte_size: int = 0,
    ) -> None:
        self._metadata = metadata or {}
        self._content_type = content_type
        self._byte_size = byte_size

    def get_blob_metadata(self, container_name: str, blob_name: str):
        class Result:
            def __init__(
                self,
                container_name: str,
                blob_name: str,
                content_type: str,
                byte_size: int,
                metadata: dict[str, str],
            ) -> None:
                self.container_name = container_name
                self.blob_name = blob_name
                self.content_type = content_type
                self.byte_size = byte_size
                self.metadata = metadata

        return Result(
            container_name,
            blob_name,
            self._content_type,
            self._byte_size,
            self._metadata,
        )


def build_settings(tmp_path: Path) -> TelemetrySettings:
    return TelemetrySettings(
        azure_webjobs_storage="UseDevelopmentStorage=true",
        event_hub_connection_string="",
        event_hub_name="fs-telemetry",
        sql_backend="sqlite",
        sql_connection_string="",
        sqlite_db_path=tmp_path / "telemetry.db",
        ops_alert_webhook_url="",
        ops_timezone="Asia/Seoul",
        raw_event_retention_days=30,
        event_logs_trigger_path="fitting-logs/poc/{date}/{name}",
        style_uploads_trigger_path="aibody-artifacts/assistant/style_uploads/{name}",
        tryon_catvton_trigger_path="catvtonoutput/{name}",
        tryon_qwen_trigger_path="qwenoutput/{name}",
        default_locale="ko-KR",
        latency_alert_threshold_ms=3000.0,
        error_rate_alert_threshold=10.0,
        style_score_alert_threshold=5.0,
        style_score_min_samples=20,
    )


def build_handlers(tmp_path: Path) -> tuple[TelemetryHandlers, SqlRepository, FakePublisher, FakeWebhook]:
    settings = build_settings(tmp_path)
    repository = SqlRepository(settings)
    publisher = FakePublisher()
    webhook = FakeWebhook()
    handlers = TelemetryHandlers(
        settings=settings,
        repository=repository,
        publisher=publisher,
        webhook_notifier=webhook,
        blob_metadata_service=FakeBlobMetadataService(),
    )
    return handlers, repository, publisher, webhook


def _png_bytes(width: int = 32, height: int = 48) -> bytes:
    image = Image.new("RGB", (width, height), color=(10, 20, 30))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_collect_ui_event_requires_required_fields(tmp_path: Path) -> None:
    handlers, _, _, _ = build_handlers(tmp_path)

    try:
        handlers.collect_ui_event({"event_name": "fs.shop.page_viewed"})
    except Exception as exc:  # noqa: BLE001
        assert "session_id" in str(exc) or "payload" in str(exc)
    else:
        raise AssertionError("validation error was expected")


def test_collect_ui_event_generates_and_persists_canonical_event(tmp_path: Path) -> None:
    handlers, repository, publisher, _ = build_handlers(tmp_path)
    payload = {
        "event_name": "fs.shop.page_viewed",
        "occurred_at": "2026-03-08T12:00:00Z",
        "session_id": "sess-001",
        "anonymous_id": "anon-001",
        "page": "catalog",
        "selected_product_code": "upper_001",
        "payload": {"source_url": "index.html"},
    }

    result = handlers.collect_ui_event(payload)

    assert result["status"] == "accepted"
    assert result["stored"] is True
    assert result["published"] is True
    assert len(publisher.events) == 1

    rows = repository.fetch_raw_events_between(
        start_utc=datetime(2026, 3, 8, 0, 0, tzinfo=timezone.utc),
        end_utc=datetime(2026, 3, 9, 0, 0, tzinfo=timezone.utc),
    )
    assert len(rows) == 1
    assert rows[0]["event_name"] == "fs.shop.page_viewed"
    assert rows[0]["page"] == "catalog"
    assert rows[0]["selected_product_code"] == "upper_001"


def test_collect_ui_event_accepts_realtime_metrics_event(tmp_path: Path) -> None:
    handlers, repository, publisher, _ = build_handlers(tmp_path)
    payload = {
        "event_name": "fs.dx.realtime_frame_processed",
        "occurred_at": "2026-03-08T12:00:00Z",
        "session_id": "sess-rt-001",
        "page": "studio",
        "payload": {
            "frame_index": 12,
            "latency_ms": 42.5,
            "face_area_ratio": 0.081,
            "blur_var": 91.2,
            "quality_flag_count": 0,
            "has_quality_issue": 0,
        },
    }

    result = handlers.collect_ui_event(payload)

    assert result["status"] == "accepted"
    assert result["stored"] is True
    assert result["published"] is True
    assert len(publisher.events) == 1

    rows = repository.fetch_raw_events_between(
        start_utc=datetime(2026, 3, 8, 0, 0, tzinfo=timezone.utc),
        end_utc=datetime(2026, 3, 9, 0, 0, tzinfo=timezone.utc),
    )
    assert len(rows) == 1
    assert rows[0]["event_name"] == "fs.dx.realtime_frame_processed"
    assert rows[0]["page"] == "studio"
    assert rows[0]["payload"]["latency_ms"] == 42.5


def test_handle_model_event_blob_republishes_existing_event(tmp_path: Path) -> None:
    handlers, repository, publisher, _ = build_handlers(tmp_path)
    blob_payload = {
        "event_id": "11111111-1111-1111-1111-111111111111",
        "event_name": "fs.chat.intent_routed",
        "event_version": 1,
        "occurred_at": "2026-03-08T12:00:00Z",
        "received_at": "2026-03-08T12:00:01Z",
        "trace_id": "22222222-2222-2222-2222-222222222222",
        "request_id": "req-1",
        "session_id": "sess-1",
        "platform": "web",
        "locale": "ko-KR",
        "privacy": {"opt_in": True, "pii_level": "L1"},
        "payload": {"routed_intent": "hybrid"},
    }

    result = handlers.handle_model_event_blob(
        blob_name="fitting-logs/poc/2026-03-08/evt_fs-chat-intent-routed_120001.json",
        payload=json.dumps(blob_payload).encode("utf-8"),
    )

    assert result["status"] == "processed"
    assert result["published"] is True
    rows = repository.fetch_raw_events_between(
        start_utc=datetime(2026, 3, 8, 0, 0, tzinfo=timezone.utc),
        end_utc=datetime(2026, 3, 9, 0, 0, tzinfo=timezone.utc),
    )
    assert len(rows) == 1
    assert rows[0]["event_name"] == "fs.chat.intent_routed"
    assert len(publisher.events) == 1


def test_handle_style_upload_blob_extracts_metadata_and_emits_event(tmp_path: Path) -> None:
    settings = build_settings(tmp_path)
    repository = SqlRepository(settings)
    publisher = FakePublisher()
    webhook = FakeWebhook()
    blob_metadata_service = FakeBlobMetadataService(
        {
            "request_id": "req-style",
            "trace_id": "33333333-3333-3333-3333-333333333333",
            "session_id": "sess-style",
            "page": "fitmate",
            "selected_product_code": "upper_005",
        },
        content_type="image/png",
        byte_size=1234,
    )
    handlers = TelemetryHandlers(
        settings=settings,
        repository=repository,
        publisher=publisher,
        webhook_notifier=webhook,
        blob_metadata_service=blob_metadata_service,
    )

    result = handlers.handle_style_upload_blob(
        container_name="aibody-artifacts",
        blob_name="assistant/style_uploads/assistant_img_xxx.png",
        payload=_png_bytes(64, 96),
    )

    assert result["status"] == "processed"
    rows = repository.fetch_raw_events_between(
        start_utc=datetime.now(timezone.utc) - timedelta(minutes=1),
        end_utc=datetime.now(timezone.utc) + timedelta(minutes=1),
    )
    assert any(row["event_name"] == "fs.fit.style_upload_completed" for row in rows)
    assert len(publisher.events) == 1
    event = publisher.events[0]
    assert event.payload["width"] == 64
    assert event.payload["height"] == 96
    assert event.payload["page"] == "fitmate"


def test_handle_tryon_blob_skips_intermediate_catvton_blob(tmp_path: Path) -> None:
    handlers, _, publisher, _ = build_handlers(tmp_path)

    result = handlers.handle_tryon_blob(
        container_name="catvtonoutput",
        blob_name="result_123.png",
        payload=_png_bytes(),
        stage="catvton",
    )

    assert result["status"] == "skipped"
    assert publisher.events == []


def test_run_ops_summary_creates_alert_once(tmp_path: Path) -> None:
    handlers, repository, _, webhook = build_handlers(tmp_path)
    repository.ensure_schema()
    now = datetime.now(timezone.utc)
    with repository._connect() as connection:  # noqa: SLF001 - targeted test setup
        cursor = connection.cursor()
        cursor.execute(
            """
            INSERT INTO stream_metrics_1m (
                window_end_utc, event_domain, request_count, error_count, error_rate,
                avg_latency_ms, avg_style_score, style_upload_count,
                tryon_completed_count, recommendation_click_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now.isoformat().replace("+00:00", "Z"),
                "fs.fit",
                10,
                2,
                20.0,
                3500.0,
                4.2,
                22,
                1,
                0,
            ),
        )
        for idx in range(20):
            cursor.execute(
                """
                INSERT INTO raw_events (
                    event_id, event_name, event_domain, occurred_at_utc, received_at_utc,
                    request_id, trace_id, session_id, user_id, anonymous_id, platform,
                    locale, language, page, selected_product_code, payload_json,
                    ingestion_source, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"evt-{idx}",
                    "fs.fit.style_scored",
                    "fs.fit",
                    now.isoformat().replace("+00:00", "Z"),
                    now.isoformat().replace("+00:00", "Z"),
                    f"req-{idx}",
                    f"00000000-0000-0000-0000-{idx:012d}",
                    "sess-a",
                    None,
                    "anon-a",
                    "web",
                    "ko-KR",
                    "ko",
                    "detail",
                    "upper_001",
                    json.dumps({"style_score": 4.2}),
                    "test_setup",
                    now.isoformat().replace("+00:00", "Z"),
                ),
            )

    result = handlers.run_ops_summary(now_utc=now)

    assert len(result["alerts_created"]) == 3
    assert len(webhook.payloads) == 3

    duplicate_run = handlers.run_ops_summary(now_utc=now)
    assert all(item["created"] is False for item in duplicate_run["alerts_created"])


def test_resolve_timezone_falls_back_for_asia_seoul() -> None:
    tz = _resolve_timezone("Asia/Seoul")
    offset = tz.utcoffset(datetime(2026, 3, 9, 0, 0))
    assert offset == timedelta(hours=9)
