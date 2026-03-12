from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is None:
        return default
    return str(value).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name, str(default))
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = _env(name, str(default))
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class TelemetrySettings:
    azure_webjobs_storage: str
    event_hub_connection_string: str
    event_hub_name: str
    sql_backend: str
    sql_connection_string: str
    sqlite_db_path: Path
    ops_alert_webhook_url: str
    ops_timezone: str
    raw_event_retention_days: int
    event_logs_trigger_path: str
    style_uploads_trigger_path: str
    tryon_catvton_trigger_path: str
    tryon_qwen_trigger_path: str
    default_locale: str
    latency_alert_threshold_ms: float
    error_rate_alert_threshold: float
    style_score_alert_threshold: float
    style_score_min_samples: int

    @property
    def storage_connection_string(self) -> str:
        return self.azure_webjobs_storage

    @property
    def sql_backend_normalized(self) -> str:
        value = self.sql_backend.strip().lower()
        if value not in {"sqlite", "pyodbc"}:
            return "sqlite"
        return value


def get_settings() -> TelemetrySettings:
    sqlite_db_path = Path(_env("SQLITE_DB_PATH", ".data/telemetry.db"))
    if not sqlite_db_path.is_absolute():
        sqlite_db_path = (Path(__file__).resolve().parent.parent / sqlite_db_path).resolve()

    return TelemetrySettings(
        azure_webjobs_storage=_env("AzureWebJobsStorage"),
        event_hub_connection_string=_env("EVENT_HUB_CONNECTION_STRING"),
        event_hub_name=_env("EVENT_HUB_NAME", "fs-telemetry"),
        sql_backend=_env("SQL_BACKEND", "sqlite"),
        sql_connection_string=_env("SQL_CONNECTION_STRING"),
        sqlite_db_path=sqlite_db_path,
        ops_alert_webhook_url=_env("OPS_ALERT_WEBHOOK_URL"),
        ops_timezone=_env("OPS_TIMEZONE", "Asia/Seoul"),
        raw_event_retention_days=max(1, _env_int("RAW_EVENT_RETENTION_DAYS", 30)),
        event_logs_trigger_path=_env("EVENT_LOGS_TRIGGER_PATH", "fitting-logs/poc/{date}/{name}"),
        style_uploads_trigger_path=_env(
            "STYLE_UPLOADS_TRIGGER_PATH",
            "aibody-artifacts/assistant/style_uploads/{name}",
        ),
        tryon_catvton_trigger_path=_env("TRYON_CATVTON_TRIGGER_PATH", "catvtonoutput/{name}"),
        tryon_qwen_trigger_path=_env("TRYON_QWEN_TRIGGER_PATH", "qwenoutput/{name}"),
        default_locale=_env("DEFAULT_LOCALE", "ko-KR"),
        latency_alert_threshold_ms=max(1.0, _env_float("LATENCY_ALERT_THRESHOLD_MS", 3000.0)),
        error_rate_alert_threshold=max(0.0, _env_float("ERROR_RATE_ALERT_THRESHOLD", 10.0)),
        style_score_alert_threshold=max(0.0, _env_float("STYLE_SCORE_ALERT_THRESHOLD", 5.0)),
        style_score_min_samples=max(1, _env_int("STYLE_SCORE_MIN_SAMPLES", 20)),
    )
