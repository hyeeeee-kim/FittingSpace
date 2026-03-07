from dotenv import load_dotenv
load_dotenv()

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8-sig",
        extra="ignore",
    )

    azure_storage_connection_string: str | None = Field(
        default=None,
        alias="AZURE_STORAGE_CONNECTION_STRING",
    )
    blob_container_name: str = Field(default="fitting-logs", alias="BLOB_CONTAINER_NAME")
    blob_prefix: str = Field(default="poc/", alias="BLOB_PREFIX")

    api_key: str | None = Field(default=None, alias="API_KEY")
    auth_enabled: bool = Field(default=True, alias="AUTH_ENABLED")

    port: int = Field(default=8000, alias="PORT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    blob_upload_timeout_sec: float = Field(default=5.0, alias="BLOB_UPLOAD_TIMEOUT_SEC")
    model_provider: Literal["mock", "azure_openai"] = Field(
        default="mock",
        alias="MODEL_PROVIDER",
    )
    azure_openai_endpoint: str | None = Field(default=None, alias="AZURE_OPENAI_ENDPOINT")
    azure_openai_api_key: str | None = Field(default=None, alias="AZURE_OPENAI_API_KEY")
    azure_openai_api_version: str = Field(
        default="2025-01-01-preview",
        alias="AZURE_OPENAI_API_VERSION",
    )
    azure_openai_deployment: str | None = Field(default=None, alias="AZURE_OPENAI_DEPLOYMENT")
    azure_openai_embeddings_deployment: str | None = Field(
        default=None,
        alias="AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT",
    )
    azure_storage_account_key: str | None = Field(
        default=None,
        alias="AZURE_STORAGE_ACCOUNT_KEY",
    )
    fallback_to_mock: bool = Field(default=True, alias="FALLBACK_TO_MOCK")
    azure_openai_timeout_seconds: float = Field(
        default=15.0,
        alias="AZURE_OPENAI_TIMEOUT_SECONDS",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
