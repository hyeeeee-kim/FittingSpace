from __future__ import annotations

import json
import logging
import mimetypes
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import cv2
import numpy as np

try:
    from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
    from azure.storage.blob import BlobSasPermissions, BlobServiceClient, ContentSettings, generate_blob_sas
except Exception:  # noqa: BLE001
    BlobServiceClient = None
    BlobSasPermissions = None
    ContentSettings = None
    generate_blob_sas = None
    ResourceExistsError = Exception
    ResourceNotFoundError = Exception


logger = logging.getLogger(__name__)


class ArtifactStore:
    def __init__(
        self,
        root: Path,
        artifact_url_prefix: str = "/artifacts",
        *,
        backend: str = "local",
        azure_blob_connection_string: str = "",
        azure_blob_container: str = "aibody-artifacts",
        azure_blob_prefix: str = "runtime",
        azure_blob_public_base_url: str = "",
    ) -> None:
        self.root = root.resolve()
        self.artifact_url_prefix = artifact_url_prefix.rstrip("/")
        self.backend = backend.strip().lower() if backend else "local"
        self.azure_blob_connection_string = azure_blob_connection_string.strip()
        self.azure_blob_container = azure_blob_container.strip() or "aibody-artifacts"
        self.azure_blob_prefix = azure_blob_prefix.strip().strip("/")
        self.azure_blob_public_base_url = azure_blob_public_base_url.strip().rstrip("/")
        self._blob_account_name = self._parse_connection_string_value(self.azure_blob_connection_string, "AccountName")
        self._blob_account_key = self._parse_connection_string_value(self.azure_blob_connection_string, "AccountKey")

        self.logs_dir = self.root / "logs"
        self.overlays_dir = self.root / "overlays"
        self.jobs_dir = self.root / "jobs"
        self.realtime_dir = self.root / "realtime"
        self.ensure_dirs()

        self._blob_service = None
        self._container = None
        if self.backend == "blob":
            try:
                self._init_blob_backend()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Blob backend init failed. Falling back to local storage. reason=%s", exc)
                self.backend = "local"
                self._blob_service = None
                self._container = None

    def ensure_dirs(self) -> None:
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.overlays_dir.mkdir(parents=True, exist_ok=True)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.realtime_dir.mkdir(parents=True, exist_ok=True)

    def save_json(self, request_id: str, payload: dict[str, Any]) -> Path:
        path = self.logs_dir / f"{request_id}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        self._upload_path_to_blob(path)
        return path

    def save_overlay(self, request_id: str, name: str, image_bgr: np.ndarray | None) -> Path | None:
        if image_bgr is None:
            return None
        path = self.overlays_dir / f"{request_id}_{name}.png"
        ok = cv2.imwrite(str(path), image_bgr)
        if not ok:
            return None
        self._upload_path_to_blob(path)
        return path

    def save_job_meta(self, job_id: str, payload: dict[str, Any]) -> Path:
        path = self.jobs_dir / f"{job_id}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        self._upload_path_to_blob(path)
        return path

    def append_jsonl(self, path: str | Path, payload: dict[str, Any]) -> Path:
        target = Path(path)
        if not target.is_absolute():
            target = (self.root / target).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(payload, ensure_ascii=False)
        with target.open("a", encoding="utf-8") as fp:
            fp.write(line + "\n")
        self._upload_path_to_blob(target)
        return target

    def load_job_meta(self, job_id: str) -> dict[str, Any] | None:
        path = self.jobs_dir / f"{job_id}.json"
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return None

        text = self._download_blob_text(path)
        if text is None:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None

    def load_text(self, relative_path: str | Path) -> str | None:
        relative = Path(relative_path)
        if relative.is_absolute():
            target = relative
        else:
            target = (self.root / relative).resolve()

        if target.exists():
            try:
                return target.read_text(encoding="utf-8-sig")
            except Exception:  # noqa: BLE001
                return None

        return self._download_blob_text(target)

    def load_json(self, relative_path: str | Path) -> Any | None:
        text = self.load_text(relative_path)
        if text is None:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None

    def list_jobs_meta(self, limit: int = 20) -> list[dict[str, Any]]:
        if self.backend != "blob" or self._container is None:
            return self._list_jobs_local(limit)

        prefix = self._blob_name_from_relative(Path("jobs"))
        if prefix and not prefix.endswith("/"):
            prefix += "/"

        blobs = list(self._container.list_blobs(name_starts_with=prefix))
        blobs.sort(key=lambda b: b.last_modified, reverse=True)

        results: list[dict[str, Any]] = []
        for blob in blobs[: max(1, limit)]:
            try:
                text = self._container.download_blob(blob.name).readall().decode("utf-8")
                payload = json.loads(text)
                results.append(payload)
            except Exception:  # noqa: BLE001
                continue
        return results

    def save_blob_bytes(
        self,
        blob_name: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
    ) -> str | None:
        if self.backend != "blob" or self._container is None:
            return None

        normalized_name = str(blob_name or "").strip().lstrip("/")
        if not normalized_name:
            return None

        kwargs: dict[str, Any] = {"overwrite": True}
        if ContentSettings is not None:
            kwargs["content_settings"] = ContentSettings(content_type=content_type or "application/octet-stream")
        if metadata:
            kwargs["metadata"] = metadata

        try:
            self._container.upload_blob(name=normalized_name, data=data, **kwargs)
        except Exception:
            return None
        return normalized_name

    def list_blobs(self, prefix: str, limit: int = 20) -> list[dict[str, Any]]:
        if self.backend != "blob" or self._container is None:
            return []

        normalized_prefix = str(prefix or "").strip().lstrip("/")
        try:
            blobs = list(self._container.list_blobs(name_starts_with=normalized_prefix))
        except Exception:
            return []

        blobs.sort(key=lambda item: item.last_modified or 0, reverse=True)
        items: list[dict[str, Any]] = []
        for blob in blobs[: max(1, limit)]:
            content_type = mimetypes.guess_type(blob.name)[0] or "application/octet-stream"
            items.append(
                {
                    "name": blob.name,
                    "size": getattr(blob, "size", None),
                    "last_modified": getattr(blob, "last_modified", None),
                    "content_type": content_type,
                }
            )
        return items

    def download_blob_bytes(self, blob_name: str) -> tuple[bytes, str] | None:
        if self.backend != "blob" or self._container is None:
            return None

        normalized_name = str(blob_name or "").strip().lstrip("/")
        if not normalized_name:
            return None

        try:
            blob_client = self._container.get_blob_client(normalized_name)
            properties = blob_client.get_blob_properties()
            payload = blob_client.download_blob().readall()
        except ResourceNotFoundError:
            return None
        except Exception:
            return None

        content_type = "application/octet-stream"
        if getattr(properties, "content_settings", None) is not None:
            content_type = properties.content_settings.content_type or content_type
        return payload, content_type

    def to_artifact_url(self, path: str | Path | None) -> str | None:
        if path is None:
            return None
        p = Path(path).resolve()
        relative = self._relative_from_root(p)
        if relative is None:
            return None

        if self.backend == "blob":
            blob_name = self._blob_name_from_relative(relative)
            if self.azure_blob_public_base_url:
                return f"{self.azure_blob_public_base_url}/{blob_name}"
            if self._blob_service is None:
                return None
            account_url = self._blob_service.url.rstrip("/")
            return f"{account_url}/{self.azure_blob_container}/{blob_name}"

        relative_posix = relative.as_posix()
        return f"{self.artifact_url_prefix}/{relative_posix}"

    def build_blob_read_url(self, blob_name: str, *, expiry_minutes: int = 30) -> str | None:
        normalized_name = str(blob_name or "").strip().lstrip("/")
        if not normalized_name:
            return None

        if (
            self.backend == "blob"
            and generate_blob_sas is not None
            and BlobSasPermissions is not None
            and self._blob_account_name
            and self._blob_account_key
        ):
            try:
                expiry_at = datetime.now(timezone.utc) + timedelta(minutes=max(1, int(expiry_minutes or 30)))
                token = generate_blob_sas(
                    account_name=self._blob_account_name,
                    account_key=self._blob_account_key,
                    container_name=self.azure_blob_container,
                    blob_name=normalized_name,
                    permission=BlobSasPermissions(read=True),
                    expiry=expiry_at,
                )
                if token:
                    safe_blob = quote(normalized_name, safe="/")
                    return (
                        f"https://{self._blob_account_name}.blob.core.windows.net/"
                        f"{self.azure_blob_container}/{safe_blob}?{token}"
                    )
            except Exception:
                pass

        if self.azure_blob_public_base_url:
            return f"{self.azure_blob_public_base_url}/{normalized_name}"
        if self._blob_service is None:
            return None
        account_url = self._blob_service.url.rstrip("/")
        return f"{account_url}/{self.azure_blob_container}/{quote(normalized_name, safe='/')}"

    def _list_jobs_local(self, limit: int = 20) -> list[dict[str, Any]]:
        paths = sorted(self.jobs_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        results: list[dict[str, Any]] = []
        for path in paths[: max(1, limit)]:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                results.append(payload)
            except json.JSONDecodeError:
                continue
        return results

    def _init_blob_backend(self) -> None:
        if BlobServiceClient is None:
            raise RuntimeError("STORAGE_BACKEND=blob requires azure-storage-blob package")
        if not self.azure_blob_connection_string:
            raise RuntimeError("AZURE_BLOB_CONNECTION_STRING is required when STORAGE_BACKEND=blob")

        self._blob_service = BlobServiceClient.from_connection_string(self.azure_blob_connection_string)
        self._container = self._blob_service.get_container_client(self.azure_blob_container)
        try:
            self._container.get_container_properties()
        except ResourceNotFoundError:
            try:
                self._container.create_container()
            except ResourceExistsError:
                pass
            except Exception:
                # Keep service running even if auto-create permission is not granted.
                pass
        except Exception:
            # Keep service running; upload calls may still succeed for existing container.
            pass

    def _upload_path_to_blob(self, path: Path) -> None:
        if self.backend != "blob" or self._container is None:
            return

        relative = self._relative_from_root(path)
        if relative is None:
            return

        blob_name = self._blob_name_from_relative(relative)
        data = path.read_bytes()
        content_type, _ = mimetypes.guess_type(path.name)
        kwargs: dict[str, Any] = {"overwrite": True}
        if ContentSettings is not None:
            kwargs["content_settings"] = ContentSettings(content_type=content_type or "application/octet-stream")

        try:
            self._container.upload_blob(name=blob_name, data=data, **kwargs)
        except Exception:
            # Do not fail API request due to remote artifact upload issue.
            return

    def _download_blob_text(self, path: Path) -> str | None:
        if self.backend != "blob" or self._container is None:
            return None

        relative = self._relative_from_root(path)
        if relative is None:
            return None
        blob_name = self._blob_name_from_relative(relative)

        try:
            return self._container.download_blob(blob_name).readall().decode("utf-8-sig")
        except ResourceNotFoundError:
            return None
        except Exception:  # noqa: BLE001
            return None

    def _relative_from_root(self, path: Path) -> Path | None:
        try:
            return path.relative_to(self.root)
        except ValueError:
            return None

    def _blob_name_from_relative(self, relative: Path) -> str:
        posix = relative.as_posix().lstrip("/")
        if self.azure_blob_prefix:
            return f"{self.azure_blob_prefix}/{posix}"
        return posix

    @staticmethod
    def _parse_connection_string_value(connection_string: str, key: str) -> str:
        target = str(key or "").strip().lower()
        if not target:
            return ""
        for part in str(connection_string or "").split(";"):
            name, sep, value = part.partition("=")
            if not sep:
                continue
            if name.strip().lower() == target:
                return value.strip()
        return ""
