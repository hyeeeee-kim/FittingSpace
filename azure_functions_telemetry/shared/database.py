from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

try:
    import pyodbc
except ImportError:  # pragma: no cover - optional at runtime
    pyodbc = None

from .config import TelemetrySettings
from .models import BlobAssetRecord, CanonicalEvent, OpsAlertRecord, StreamMetricRow, event_domain


_SQLITE_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS raw_events (
        event_id TEXT PRIMARY KEY,
        event_name TEXT NOT NULL,
        event_domain TEXT NOT NULL,
        occurred_at_utc TEXT NOT NULL,
        received_at_utc TEXT NOT NULL,
        request_id TEXT NOT NULL,
        trace_id TEXT NOT NULL,
        session_id TEXT,
        user_id TEXT,
        anonymous_id TEXT,
        platform TEXT,
        locale TEXT,
        language TEXT,
        page TEXT,
        selected_product_code TEXT,
        payload_json TEXT NOT NULL,
        ingestion_source TEXT NOT NULL,
        created_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS blob_assets (
        asset_key TEXT PRIMARY KEY,
        asset_type TEXT NOT NULL,
        container_name TEXT NOT NULL,
        blob_name TEXT NOT NULL,
        content_type TEXT,
        byte_size INTEGER NOT NULL,
        width INTEGER,
        height INTEGER,
        created_at_utc TEXT NOT NULL,
        request_id TEXT,
        trace_id TEXT,
        session_id TEXT,
        metadata_json TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS stream_metrics_1m (
        window_end_utc TEXT NOT NULL,
        event_domain TEXT NOT NULL,
        request_count INTEGER NOT NULL,
        error_count INTEGER NOT NULL,
        error_rate REAL NOT NULL,
        avg_latency_ms REAL,
        avg_style_score REAL,
        style_upload_count INTEGER NOT NULL,
        tryon_completed_count INTEGER NOT NULL,
        recommendation_click_count INTEGER NOT NULL,
        PRIMARY KEY (window_end_utc, event_domain)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS assistant_metrics_windowed (
        window_end_utc TEXT NOT NULL,
        window_minutes INTEGER NOT NULL,
        assistant_request_count INTEGER NOT NULL,
        chat_request_count INTEGER NOT NULL,
        style_request_count INTEGER NOT NULL,
        orchestrate_request_count INTEGER NOT NULL,
        routed_chat_count INTEGER NOT NULL,
        routed_style_count INTEGER NOT NULL,
        routed_recommend_count INTEGER NOT NULL,
        routed_hybrid_count INTEGER NOT NULL,
        error_count INTEGER NOT NULL,
        error_rate REAL NOT NULL,
        avg_latency_ms REAL,
        avg_tokens_in REAL,
        avg_tokens_out REAL,
        avg_style_score REAL,
        avg_recommendation_hit_count REAL,
        style_upload_count INTEGER NOT NULL,
        style_scored_count INTEGER NOT NULL,
        recommendation_click_count INTEGER NOT NULL,
        recommendation_success_count INTEGER NOT NULL,
        upload_to_style_rate REAL NOT NULL,
        style_to_recommend_rate REAL NOT NULL,
        upload_to_recommend_rate REAL NOT NULL,
        hybrid_request_count INTEGER NOT NULL,
        hybrid_success_count INTEGER NOT NULL,
        hybrid_success_rate REAL NOT NULL,
        PRIMARY KEY (window_end_utc, window_minutes)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS realtime_metrics_windowed (
        window_end_utc TEXT NOT NULL,
        window_minutes INTEGER NOT NULL,
        session_started_count INTEGER NOT NULL,
        session_stopped_count INTEGER NOT NULL,
        frame_sample_count INTEGER NOT NULL,
        quality_issue_frame_count INTEGER NOT NULL,
        high_latency_frame_count INTEGER NOT NULL,
        avg_latency_ms REAL,
        avg_face_area_ratio REAL,
        avg_blur_var REAL,
        avg_yaw REAL,
        avg_roll REAL,
        avg_r1_shoulder_hip REAL,
        avg_r2_waist_hip REAL,
        avg_r3_waist_shoulder REAL,
        avg_r4_abdomen REAL,
        avg_bmi REAL,
        PRIMARY KEY (window_end_utc, window_minutes)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS realtime_anomaly_windowed (
        window_end_utc TEXT NOT NULL PRIMARY KEY,
        frame_sample_count INTEGER NOT NULL,
        avg_latency_ms REAL,
        avg_blur_var REAL,
        avg_face_area_ratio REAL,
        latency_anomaly_score REAL,
        latency_is_anomaly INTEGER NOT NULL,
        blur_anomaly_score REAL,
        blur_is_anomaly INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ops_alert_log (
        alert_id TEXT PRIMARY KEY,
        alert_type TEXT NOT NULL,
        window_end_utc TEXT NOT NULL,
        severity TEXT NOT NULL,
        message TEXT NOT NULL,
        sent_at_utc TEXT,
        status TEXT NOT NULL,
        UNIQUE (alert_type, window_end_utc)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS daily_ops_summary (
        summary_date TEXT PRIMARY KEY,
        summary_json TEXT NOT NULL,
        created_at_utc TEXT NOT NULL
    )
    """,
)

_MSSQL_SCHEMA = (
    """
    IF OBJECT_ID(N'dbo.raw_events', N'U') IS NULL
    CREATE TABLE dbo.raw_events (
        event_id NVARCHAR(64) PRIMARY KEY,
        event_name NVARCHAR(128) NOT NULL,
        event_domain NVARCHAR(32) NOT NULL,
        occurred_at_utc DATETIME2 NOT NULL,
        received_at_utc DATETIME2 NOT NULL,
        request_id NVARCHAR(128) NOT NULL,
        trace_id NVARCHAR(64) NOT NULL,
        session_id NVARCHAR(128) NULL,
        user_id NVARCHAR(128) NULL,
        anonymous_id NVARCHAR(128) NULL,
        platform NVARCHAR(32) NULL,
        locale NVARCHAR(32) NULL,
        language NVARCHAR(16) NULL,
        page NVARCHAR(64) NULL,
        selected_product_code NVARCHAR(128) NULL,
        payload_json NVARCHAR(MAX) NOT NULL,
        ingestion_source NVARCHAR(64) NOT NULL,
        created_at_utc DATETIME2 NOT NULL
    )
    """,
    """
    IF OBJECT_ID(N'dbo.blob_assets', N'U') IS NULL
    CREATE TABLE dbo.blob_assets (
        asset_key NVARCHAR(512) PRIMARY KEY,
        asset_type NVARCHAR(64) NOT NULL,
        container_name NVARCHAR(128) NOT NULL,
        blob_name NVARCHAR(384) NOT NULL,
        content_type NVARCHAR(128) NULL,
        byte_size BIGINT NOT NULL,
        width INT NULL,
        height INT NULL,
        created_at_utc DATETIME2 NOT NULL,
        request_id NVARCHAR(128) NULL,
        trace_id NVARCHAR(64) NULL,
        session_id NVARCHAR(128) NULL,
        metadata_json NVARCHAR(MAX) NOT NULL
    )
    """,
    """
    IF OBJECT_ID(N'dbo.stream_metrics_1m', N'U') IS NULL
    CREATE TABLE dbo.stream_metrics_1m (
        window_end_utc DATETIME2 NOT NULL,
        event_domain NVARCHAR(32) NOT NULL,
        request_count INT NOT NULL,
        error_count INT NOT NULL,
        error_rate FLOAT NOT NULL,
        avg_latency_ms FLOAT NULL,
        avg_style_score FLOAT NULL,
        style_upload_count INT NOT NULL,
        tryon_completed_count INT NOT NULL,
        recommendation_click_count INT NOT NULL,
        CONSTRAINT PK_stream_metrics_1m PRIMARY KEY (window_end_utc, event_domain)
    )
    """,
    """
    IF OBJECT_ID(N'dbo.assistant_metrics_windowed', N'U') IS NULL
    CREATE TABLE dbo.assistant_metrics_windowed (
        window_end_utc DATETIME2 NOT NULL,
        window_minutes INT NOT NULL,
        assistant_request_count INT NOT NULL,
        chat_request_count INT NOT NULL,
        style_request_count INT NOT NULL,
        orchestrate_request_count INT NOT NULL,
        routed_chat_count INT NOT NULL,
        routed_style_count INT NOT NULL,
        routed_recommend_count INT NOT NULL,
        routed_hybrid_count INT NOT NULL,
        error_count INT NOT NULL,
        error_rate FLOAT NOT NULL,
        avg_latency_ms FLOAT NULL,
        avg_tokens_in FLOAT NULL,
        avg_tokens_out FLOAT NULL,
        avg_style_score FLOAT NULL,
        avg_recommendation_hit_count FLOAT NULL,
        style_upload_count INT NOT NULL,
        style_scored_count INT NOT NULL,
        recommendation_click_count INT NOT NULL,
        recommendation_success_count INT NOT NULL,
        upload_to_style_rate FLOAT NOT NULL,
        style_to_recommend_rate FLOAT NOT NULL,
        upload_to_recommend_rate FLOAT NOT NULL,
        hybrid_request_count INT NOT NULL,
        hybrid_success_count INT NOT NULL,
        hybrid_success_rate FLOAT NOT NULL,
        CONSTRAINT PK_assistant_metrics_windowed PRIMARY KEY (window_end_utc, window_minutes)
    )
    """,
    """
    IF OBJECT_ID(N'dbo.realtime_metrics_windowed', N'U') IS NULL
    CREATE TABLE dbo.realtime_metrics_windowed (
        window_end_utc DATETIME2 NOT NULL,
        window_minutes INT NOT NULL,
        session_started_count INT NOT NULL,
        session_stopped_count INT NOT NULL,
        frame_sample_count INT NOT NULL,
        quality_issue_frame_count INT NOT NULL,
        high_latency_frame_count INT NOT NULL,
        avg_latency_ms FLOAT NULL,
        avg_face_area_ratio FLOAT NULL,
        avg_blur_var FLOAT NULL,
        avg_yaw FLOAT NULL,
        avg_roll FLOAT NULL,
        avg_r1_shoulder_hip FLOAT NULL,
        avg_r2_waist_hip FLOAT NULL,
        avg_r3_waist_shoulder FLOAT NULL,
        avg_r4_abdomen FLOAT NULL,
        avg_bmi FLOAT NULL,
        CONSTRAINT PK_realtime_metrics_windowed PRIMARY KEY (window_end_utc, window_minutes)
    )
    """,
    """
    IF OBJECT_ID(N'dbo.realtime_anomaly_windowed', N'U') IS NULL
    CREATE TABLE dbo.realtime_anomaly_windowed (
        window_end_utc DATETIME2 NOT NULL,
        frame_sample_count INT NOT NULL,
        avg_latency_ms FLOAT NULL,
        avg_blur_var FLOAT NULL,
        avg_face_area_ratio FLOAT NULL,
        latency_anomaly_score FLOAT NULL,
        latency_is_anomaly INT NOT NULL,
        blur_anomaly_score FLOAT NULL,
        blur_is_anomaly INT NOT NULL,
        CONSTRAINT PK_realtime_anomaly_windowed PRIMARY KEY (window_end_utc)
    )
    """,
    """
    IF OBJECT_ID(N'dbo.ops_alert_log', N'U') IS NULL
    CREATE TABLE dbo.ops_alert_log (
        alert_id NVARCHAR(64) PRIMARY KEY,
        alert_type NVARCHAR(64) NOT NULL,
        window_end_utc DATETIME2 NOT NULL,
        severity NVARCHAR(16) NOT NULL,
        message NVARCHAR(1000) NOT NULL,
        sent_at_utc DATETIME2 NULL,
        status NVARCHAR(32) NOT NULL,
        CONSTRAINT UQ_ops_alert_log UNIQUE (alert_type, window_end_utc)
    )
    """,
    """
    IF OBJECT_ID(N'dbo.daily_ops_summary', N'U') IS NULL
    CREATE TABLE dbo.daily_ops_summary (
        summary_date DATE PRIMARY KEY,
        summary_json NVARCHAR(MAX) NOT NULL,
        created_at_utc DATETIME2 NOT NULL
    )
    """,
)


class SqlRepository:
    def __init__(self, settings: TelemetrySettings) -> None:
        self._settings = settings
        self._schema_ready = False
        self._schema_lock = threading.Lock()

    @contextmanager
    def _connect(self) -> Iterator[Any]:
        backend = self._settings.sql_backend_normalized
        if backend == "pyodbc":
            if pyodbc is None:
                raise RuntimeError("pyodbc is required when SQL_BACKEND=pyodbc")
            connection = pyodbc.connect(self._settings.sql_connection_string)
        else:
            db_path = Path(self._settings.sqlite_db_path)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(db_path)
            connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._schema_lock:
            if self._schema_ready:
                return
            statements = (
                _MSSQL_SCHEMA
                if self._settings.sql_backend_normalized == "pyodbc"
                else _SQLITE_SCHEMA
            )
            with self._connect() as connection:
                cursor = connection.cursor()
                for statement in statements:
                    cursor.execute(statement)
            self._schema_ready = True

    def upsert_raw_event(self, event: CanonicalEvent, *, ingestion_source: str) -> bool:
        self.ensure_schema()
        payload_json = json.dumps(event.payload, ensure_ascii=False, sort_keys=True)
        page = _payload_string(event.payload, "page")
        selected_product_code = _payload_string(event.payload, "selected_product_code")
        created_at_utc = _iso_utc(datetime.now(timezone.utc))

        with self._connect() as connection:
            cursor = connection.cursor()
            if self._record_exists(cursor, "raw_events", "event_id", str(event.event_id)):
                return False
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
                    str(event.event_id),
                    event.event_name,
                    event_domain(event.event_name),
                    _iso_utc(event.occurred_at),
                    _iso_utc(event.received_at),
                    event.request_id,
                    str(event.trace_id),
                    event.session_id,
                    event.user_id,
                    event.anonymous_id,
                    event.platform,
                    event.locale,
                    event.language.value if event.language is not None else None,
                    page,
                    selected_product_code,
                    payload_json,
                    ingestion_source,
                    created_at_utc,
                ),
            )
        return True

    def upsert_blob_asset(self, asset: BlobAssetRecord) -> bool:
        self.ensure_schema()
        with self._connect() as connection:
            cursor = connection.cursor()
            if self._record_exists(cursor, "blob_assets", "asset_key", asset.asset_key):
                return False
            cursor.execute(
                """
                INSERT INTO blob_assets (
                    asset_key, asset_type, container_name, blob_name, content_type,
                    byte_size, width, height, created_at_utc, request_id, trace_id,
                    session_id, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    asset.asset_key,
                    asset.asset_type,
                    asset.container_name,
                    asset.blob_name,
                    asset.content_type,
                    int(asset.byte_size),
                    asset.width,
                    asset.height,
                    _iso_utc(asset.created_at_utc),
                    asset.request_id,
                    asset.trace_id,
                    asset.session_id,
                    asset.metadata_json,
                ),
            )
        return True

    def fetch_recent_metrics(self, *, since_utc: datetime) -> list[StreamMetricRow]:
        self.ensure_schema()
        rows: list[StreamMetricRow] = []
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT window_end_utc, event_domain, request_count, error_count, error_rate,
                       avg_latency_ms, avg_style_score, style_upload_count,
                       tryon_completed_count, recommendation_click_count
                FROM stream_metrics_1m
                WHERE window_end_utc >= ?
                ORDER BY window_end_utc ASC, event_domain ASC
                """,
                (_iso_utc(since_utc),),
            )
            for row in cursor.fetchall():
                rows.append(
                    StreamMetricRow(
                        window_end_utc=_parse_dt(row[0]),
                        event_domain=str(row[1]),
                        request_count=int(row[2] or 0),
                        error_count=int(row[3] or 0),
                        error_rate=float(row[4] or 0.0),
                        avg_latency_ms=float(row[5]) if row[5] is not None else None,
                        avg_style_score=float(row[6]) if row[6] is not None else None,
                        style_upload_count=int(row[7] or 0),
                        tryon_completed_count=int(row[8] or 0),
                        recommendation_click_count=int(row[9] or 0),
                    )
                )
        return rows

    def count_style_score_events(self, *, since_utc: datetime) -> int:
        self.ensure_schema()
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT COUNT(*)
                FROM raw_events
                WHERE event_name = ? AND occurred_at_utc >= ?
                """,
                ("fs.fit.style_scored", _iso_utc(since_utc)),
            )
            row = cursor.fetchone()
            return int(row[0] or 0) if row else 0

    def alert_exists(self, *, alert_type: str, window_end_utc: datetime) -> bool:
        self.ensure_schema()
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT 1 FROM ops_alert_log WHERE alert_type = ? AND window_end_utc = ?",
                (alert_type, _iso_utc(window_end_utc)),
            )
            return cursor.fetchone() is not None

    def insert_ops_alert(self, alert: OpsAlertRecord) -> bool:
        self.ensure_schema()
        with self._connect() as connection:
            cursor = connection.cursor()
            if self._record_exists(cursor, "ops_alert_log", "alert_id", alert.alert_id):
                return False
            cursor.execute(
                """
                INSERT INTO ops_alert_log (
                    alert_id, alert_type, window_end_utc, severity, message, sent_at_utc, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    alert.alert_id,
                    alert.alert_type,
                    _iso_utc(alert.window_end_utc),
                    alert.severity,
                    alert.message,
                    _iso_utc(alert.sent_at_utc) if alert.sent_at_utc else None,
                    alert.status,
                ),
            )
        return True

    def upsert_daily_summary(self, *, summary_date: date, summary_json: dict[str, Any]) -> None:
        self.ensure_schema()
        encoded = json.dumps(summary_json, ensure_ascii=False, sort_keys=True)
        created_at_utc = _iso_utc(datetime.now(timezone.utc))
        with self._connect() as connection:
            cursor = connection.cursor()
            if self._record_exists(cursor, "daily_ops_summary", "summary_date", summary_date.isoformat()):
                cursor.execute(
                    """
                    UPDATE daily_ops_summary
                    SET summary_json = ?, created_at_utc = ?
                    WHERE summary_date = ?
                    """,
                    (encoded, created_at_utc, summary_date.isoformat()),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO daily_ops_summary (summary_date, summary_json, created_at_utc)
                    VALUES (?, ?, ?)
                    """,
                    (summary_date.isoformat(), encoded, created_at_utc),
                )

    def fetch_raw_events_between(self, *, start_utc: datetime, end_utc: datetime) -> list[dict[str, Any]]:
        self.ensure_schema()
        items: list[dict[str, Any]] = []
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT event_name, event_domain, payload_json, occurred_at_utc, page, selected_product_code
                FROM raw_events
                WHERE occurred_at_utc >= ? AND occurred_at_utc < ?
                ORDER BY occurred_at_utc ASC
                """,
                (_iso_utc(start_utc), _iso_utc(end_utc)),
            )
            for row in cursor.fetchall():
                items.append(
                    {
                        "event_name": str(row[0]),
                        "event_domain": str(row[1]),
                        "payload": json.loads(str(row[2] or "{}")),
                        "occurred_at_utc": _parse_dt(row[3]),
                        "page": row[4],
                        "selected_product_code": row[5],
                    }
                )
        return items

    def count_alerts_between(self, *, start_utc: datetime, end_utc: datetime) -> int:
        self.ensure_schema()
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT COUNT(*)
                FROM ops_alert_log
                WHERE window_end_utc >= ? AND window_end_utc < ?
                """,
                (_iso_utc(start_utc), _iso_utc(end_utc)),
            )
            row = cursor.fetchone()
            return int(row[0] or 0) if row else 0

    def delete_raw_events_older_than(self, *, cutoff_utc: datetime) -> int:
        self.ensure_schema()
        with self._connect() as connection:
            cursor = connection.cursor()
            cursor.execute(
                "DELETE FROM raw_events WHERE occurred_at_utc < ?",
                (_iso_utc(cutoff_utc),),
            )
            deleted = cursor.rowcount
        return max(0, int(deleted or 0))

    @staticmethod
    def _record_exists(cursor: Any, table: str, field_name: str, value: str) -> bool:
        cursor.execute(f"SELECT 1 FROM {table} WHERE {field_name} = ?", (value,))
        return cursor.fetchone() is not None


def _payload_string(payload: dict[str, Any], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _iso_utc(value: datetime) -> str:
    current = value.astimezone(timezone.utc)
    return current.isoformat().replace("+00:00", "Z")


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
