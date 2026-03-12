from __future__ import annotations

from dataclasses import dataclass

try:
    from azure.storage.blob import BlobServiceClient
except ImportError:  # pragma: no cover - optional at runtime
    BlobServiceClient = None


@dataclass(frozen=True)
class BlobMetadata:
    container_name: str
    blob_name: str
    content_type: str
    byte_size: int
    metadata: dict[str, str]


class BlobMetadataService:
    def __init__(self, connection_string: str) -> None:
        self._connection_string = str(connection_string or "").strip()
        self._service_client: BlobServiceClient | None = None

    def get_blob_metadata(self, container_name: str, blob_name: str) -> BlobMetadata | None:
        if not self._connection_string or BlobServiceClient is None:
            return None
        if self._service_client is None:
            self._service_client = BlobServiceClient.from_connection_string(self._connection_string)
        blob_client = self._service_client.get_blob_client(container=container_name, blob=blob_name)
        properties = blob_client.get_blob_properties()
        content_type = (
            getattr(getattr(properties, "content_settings", None), "content_type", None)
            or "application/octet-stream"
        )
        size = int(getattr(properties, "size", 0) or 0)
        metadata = {
            str(key or "").strip().lower(): str(value or "").strip()
            for key, value in (getattr(properties, "metadata", None) or {}).items()
            if str(key or "").strip()
        }
        return BlobMetadata(
            container_name=container_name,
            blob_name=blob_name,
            content_type=content_type,
            byte_size=size,
            metadata=metadata,
        )


def split_binding_name(binding_name: str) -> tuple[str, str]:
    normalized = str(binding_name or "").strip().lstrip("/")
    if "/" not in normalized:
        raise ValueError(f"invalid blob binding name: {binding_name}")
    container_name, blob_name = normalized.split("/", 1)
    return container_name, blob_name
