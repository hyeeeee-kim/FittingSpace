from __future__ import annotations

import asyncio
import json
import re
from datetime import timezone

from azure.core.exceptions import AzureError, ResourceExistsError
from azure.storage.blob import ContentSettings
from azure.storage.blob.aio import BlobServiceClient, ContainerClient

from app.core.config import Settings
from app.schemas.events import EventEnvelope, sanitize_event_name_for_blob

_ALLOWED_PREFIX_CHARS = re.compile(r"[^A-Za-z0-9/_-]")


class StorageUploadError(Exception):
    pass


def sanitize_blob_prefix(prefix: str) -> str:
    cleaned = prefix.replace("\\", "/").strip()
    cleaned = _ALLOWED_PREFIX_CHARS.sub("-", cleaned)
    cleaned = re.sub(r"/+", "/", cleaned)
    cleaned = cleaned.lstrip("/")

    if cleaned and not cleaned.endswith("/"):
        cleaned += "/"

    return cleaned


class BlobStorageService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._blob_prefix = sanitize_blob_prefix(settings.blob_prefix)

        self._service_client: BlobServiceClient | None = None
        self._container_client: ContainerClient | None = None
        self._container_ready = False
        self._lock = asyncio.Lock()

    async def _get_container_client(self) -> ContainerClient:
        if self._container_client and self._container_ready:
            return self._container_client

        async with self._lock:
            if self._container_client and self._container_ready:
                return self._container_client

            if not self._settings.azure_storage_connection_string:
                raise StorageUploadError("AZURE_STORAGE_CONNECTION_STRING is not configured")

            if not self._service_client:
                self._service_client = BlobServiceClient.from_connection_string(
                    self._settings.azure_storage_connection_string
                )

            if not self._container_client:
                self._container_client = self._service_client.get_container_client(
                    self._settings.blob_container_name
                )

            try:
                await self._container_client.create_container()
            except ResourceExistsError:
                pass
            except AzureError as exc:
                raise StorageUploadError(f"failed to ensure container: {exc}") from exc

            self._container_ready = True
            return self._container_client

    def build_blob_name(self, event: EventEnvelope) -> str:
        received_at = event.received_at
        if received_at.tzinfo is None:
            received_at = received_at.replace(tzinfo=timezone.utc)
        received_at = received_at.astimezone(timezone.utc)

        date_part = received_at.strftime("%Y-%m-%d")
        time_part = received_at.strftime("%H%M%S")
        safe_event_name = sanitize_event_name_for_blob(event.event_name)

        return (
            f"{self._blob_prefix}{date_part}/"
            f"evt_{safe_event_name}_{time_part}_{event.event_id}.json"
        )

    async def upload_event(self, event: EventEnvelope) -> str:
        blob_name = self.build_blob_name(event)
        body = json.dumps(event.model_dump(mode="json"), ensure_ascii=False).encode("utf-8")

        try:
            container_client = await self._get_container_client()
            await asyncio.wait_for(
                container_client.upload_blob(
                    name=blob_name,
                    data=body,
                    overwrite=False,
                    content_settings=ContentSettings(
                        content_type="application/json; charset=utf-8"
                    ),
                ),
                timeout=self._settings.blob_upload_timeout_sec,
            )
            return blob_name
        except StorageUploadError:
            raise
        except ImportError as exc:
            raise StorageUploadError(
                "blob async transport dependency missing (install aiohttp)"
            ) from exc
        except asyncio.TimeoutError as exc:
            raise StorageUploadError("blob upload timed out") from exc
        except AzureError as exc:
            raise StorageUploadError(f"blob upload failed: {exc}") from exc

    async def close(self) -> None:
        if self._service_client:
            await self._service_client.close()
