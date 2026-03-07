from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from azure.storage.blob import BlobSasPermissions, generate_blob_sas


class BlobSASError(Exception):
    pass


class BlobSASService:
    def __init__(self, *, account_name: str, account_key: str, expiry_minutes: int = 30) -> None:
        self._account_name = account_name
        self._account_key = account_key
        self._expiry_minutes = expiry_minutes

    def generate_blob_read_url(self, *, container: str, blob: str) -> str:
        if not container or not blob:
            raise BlobSASError("container and blob are required for SAS URL generation")

        expiry_at = datetime.now(timezone.utc) + timedelta(minutes=self._expiry_minutes)
        token = generate_blob_sas(
            account_name=self._account_name,
            account_key=self._account_key,
            container_name=container,
            blob_name=blob,
            permission=BlobSasPermissions(read=True),
            expiry=expiry_at,
        )
        if not token:
            raise BlobSASError("failed to generate SAS token")

        safe_blob = quote(blob, safe="/")
        return (
            f"https://{self._account_name}.blob.core.windows.net/"
            f"{container}/{safe_blob}?{token}"
        )
