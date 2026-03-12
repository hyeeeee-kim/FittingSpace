from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


ENV_FILE = (Path(__file__).resolve().parent.parent / ".env").resolve()
load_dotenv(dotenv_path=ENV_FILE)


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    value = value.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    return default


def _parse_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


def _parse_csv(value: str | None, default: list[str]) -> list[str]:
    if value is None:
        return default
    raw = value.strip()
    if not raw:
        return default
    parts = [item.strip() for item in raw.split(",")]
    return [item for item in parts if item]


@dataclass(frozen=True)
class Settings:
    app_env: str
    log_level: str
    storage_root: Path
    storage_backend: str
    artifact_url_prefix: str
    max_upload_mb: int
    queue_max_size: int
    azure_blob_connection_string: str
    azure_blob_container: str
    azure_blob_prefix: str
    azure_blob_public_base_url: str
    decart_api_key: str
    decart_enabled_default: bool
    decart_mock_mode: bool
    decart_base_url: str
    decart_session_path: str
    cors_allow_origins: list[str]
    photo_storage_connection_string: str
    photo_input_container: str
    photo_model_container: str
    photo_model_file_name: str
    photo_segmentation_container: str
    photo_qwen_output_container: str
    photo_catvton_output_container: str
    photo_background_container: str
    photo_catvton_api_url: str
    photo_catvton_api_key: str
    photo_qwen_space_id: str
    photo_hf_token: str
    photo_qwen_http_timeout_sec: int
    photo_qwen_init_retries: int
    assistant_internal_base_url: str
    assistant_internal_api_key: str
    assistant_timeout_health_sec: int
    assistant_timeout_chat_sec: int
    assistant_timeout_recommend_sec: int
    assistant_timeout_orchestrate_sec: int
    assistant_timeout_style_sec: int
    telemetry_collect_url: str
    telemetry_api_key: str
    telemetry_timeout_sec: int


def _env_first(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return default


def get_settings() -> Settings:
    storage_root = Path(os.getenv("STORAGE_ROOT", "runtime"))
    if not storage_root.is_absolute():
        storage_root = (Path.cwd() / storage_root).resolve()
    storage_backend = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    if storage_backend not in {"local", "blob"}:
        storage_backend = "local"

    return Settings(
        app_env=os.getenv("APP_ENV", "local"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        storage_root=storage_root,
        storage_backend=storage_backend,
        artifact_url_prefix=os.getenv("ARTIFACT_URL_PREFIX", "/artifacts").strip() or "/artifacts",
        max_upload_mb=max(1, _parse_int(os.getenv("MAX_UPLOAD_MB", "15"), default=15)),
        queue_max_size=max(1, _parse_int(os.getenv("QUEUE_MAX_SIZE", "16"), default=16)),
        azure_blob_connection_string=os.getenv("AZURE_BLOB_CONNECTION_STRING", "").strip(),
        azure_blob_container=os.getenv("AZURE_BLOB_CONTAINER", "aibody-artifacts").strip() or "aibody-artifacts",
        azure_blob_prefix=os.getenv("AZURE_BLOB_PREFIX", "runtime").strip().strip("/"),
        azure_blob_public_base_url=os.getenv("AZURE_BLOB_PUBLIC_BASE_URL", "").strip().rstrip("/"),
        decart_api_key=os.getenv("DECART_API_KEY", "").strip(),
        decart_enabled_default=_parse_bool(os.getenv("DECART_ENABLED", "false"), default=False),
        decart_mock_mode=_parse_bool(os.getenv("DECART_MOCK_MODE", "true"), default=True),
        decart_base_url=os.getenv("DECART_BASE_URL", "https://api.decart.ai").rstrip("/"),
        decart_session_path=os.getenv("DECART_SESSION_PATH", "/v1/realtime/sessions"),
        cors_allow_origins=_parse_csv(
            os.getenv(
                "CORS_ALLOW_ORIGINS",
                "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5500,http://localhost:5500,http://127.0.0.1:8080,http://localhost:8080",
            ),
            default=["http://127.0.0.1:8000", "http://localhost:8000", "http://127.0.0.1:8080", "http://localhost:8080"],
        ),
        photo_storage_connection_string=_env_first("PHOTO_STORAGE_CONNECTION_STRING", "STORAGE_CONNECTION_STRING", "AZURE_BLOB_CONNECTION_STRING"),
        photo_input_container=_env_first("PHOTO_INPUT_CONTAINER", "INPUT_CONTAINER_NAME", default="input").strip("/"),
        photo_model_container=_env_first("PHOTO_MODEL_CONTAINER", "MODEL_CONTAINER_NAME", default="model").strip("/"),
        photo_model_file_name=_env_first("PHOTO_MODEL_FILE_NAME", "MODEL_FILE_NAME", default="yolov8n-seg.pt"),
        photo_segmentation_container=_env_first("PHOTO_SEGMENTATION_CONTAINER", "SEGMENTATION_CONTAINER_NAME", default="segmentation").strip("/"),
        photo_qwen_output_container=_env_first("PHOTO_QWEN_OUTPUT_CONTAINER", "QWEN_OUTPUT_CONTAINER_NAME", default="qwenoutput").strip("/"),
        photo_catvton_output_container=_env_first("PHOTO_CATVTON_OUTPUT_CONTAINER", "CATVTON_OUTPUT_CONTAINER_NAME", default="catvtonoutput").strip("/"),
        photo_background_container=_env_first("PHOTO_BACKGROUND_CONTAINER", "BACKGROUND_CONTAINER_NAME", default="background").strip("/"),
        photo_catvton_api_url=_env_first("PHOTO_CATVTON_API_URL", "CATVTON_API_URL"),
        photo_catvton_api_key=_env_first("PHOTO_CATVTON_API_KEY", "CATVTON_API_KEY"),
        photo_qwen_space_id=_env_first("PHOTO_QWEN_SPACE_ID", "QWEN_SPACE_ID"),
        photo_hf_token=_env_first("PHOTO_HF_TOKEN", "HF_TOKEN"),
        photo_qwen_http_timeout_sec=max(30, _parse_int(_env_first("PHOTO_QWEN_HTTP_TIMEOUT_SEC", "QWEN_HTTP_TIMEOUT_SEC", default="180"), default=180)),
        photo_qwen_init_retries=max(1, _parse_int(_env_first("PHOTO_QWEN_INIT_RETRIES", "QWEN_INIT_RETRIES", default="2"), default=2)),
        assistant_internal_base_url=_env_first("LLM_INTERNAL_BASE_URL", "ASSISTANT_INTERNAL_BASE_URL", default="http://127.0.0.1:8100").rstrip("/"),
        assistant_internal_api_key=_env_first("LLM_INTERNAL_API_KEY", "ASSISTANT_INTERNAL_API_KEY"),
        assistant_timeout_health_sec=max(1, _parse_int(os.getenv("LLM_TIMEOUT_HEALTH_SEC", "5"), default=5)),
        assistant_timeout_chat_sec=max(1, _parse_int(os.getenv("LLM_TIMEOUT_CHAT_SEC", "8"), default=8)),
        assistant_timeout_recommend_sec=max(1, _parse_int(os.getenv("LLM_TIMEOUT_RECOMMEND_SEC", "8"), default=8)),
        assistant_timeout_orchestrate_sec=max(1, _parse_int(os.getenv("LLM_TIMEOUT_ORCHESTRATE_SEC", "15"), default=15)),
        assistant_timeout_style_sec=max(1, _parse_int(os.getenv("LLM_TIMEOUT_STYLE_SEC", "20"), default=20)),
        telemetry_collect_url=_env_first("TELEMETRY_COLLECT_URL", "EVENTS_COLLECT_URL", default="").rstrip("/"),
        telemetry_api_key=_env_first("TELEMETRY_API_KEY", "EVENTS_API_KEY"),
        telemetry_timeout_sec=max(1, _parse_int(os.getenv("TELEMETRY_TIMEOUT_SEC", "3"), default=3)),
    )


settings = get_settings()
