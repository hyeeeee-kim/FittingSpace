from __future__ import annotations

import base64
import mimetypes
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import cv2
import httpx
import numpy as np
from azure.storage.blob import BlobServiceClient, ContentSettings

from mvp_api.settings import Settings


class PhotoTryOnError(Exception):
    pass


class PhotoTryOnService:
    _IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff"}

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._blob_service: BlobServiceClient | None = None
        self._yolo_model: Any = None
        self._qwen_client: Any = None
        self._gradio_handle_file: Any = None
        self._model_dir = (settings.storage_root / "models").resolve()
        self._model_dir.mkdir(parents=True, exist_ok=True)

    @property
    def is_enabled(self) -> bool:
        return bool(self.settings.photo_storage_connection_string)

    def list_backgrounds(self, limit: int = 24) -> list[dict[str, Any]]:
        container = self._require_container(self.settings.photo_background_container, "background container")
        blobs = list(self._container(container).list_blobs())
        blobs.sort(key=lambda item: (item.last_modified or 0), reverse=True)
        items: list[dict[str, Any]] = []
        for blob in blobs:
            name = str(blob.name or "").strip()
            if not self._is_image_name(name):
                continue
            items.append(
                {
                    "filename": name,
                    "size": getattr(blob, "size", None),
                    "captured_at": getattr(blob, "last_modified", None).isoformat() if getattr(blob, "last_modified", None) else None,
                }
            )
            if len(items) >= max(1, limit):
                break
        return items

    def get_background_image(self, filename: str) -> tuple[bytes, str]:
        container = self._require_container(self.settings.photo_background_container, "background container")
        return self.download_blob_bytes(container, filename)

    def get_catvton_result(self, filename: str) -> tuple[bytes, str]:
        container = self._require_container(self.settings.photo_catvton_output_container, "CatVTON output container")
        return self.download_blob_bytes(container, filename)

    def get_qwen_result(self, filename: str) -> tuple[bytes, str]:
        container = self._require_container(self.settings.photo_qwen_output_container, "Qwen output container")
        return self.download_blob_bytes(container, filename)

    def segment_image(self, *, filename: str, content: bytes) -> dict[str, Any]:
        self._require_blob_enabled()
        safe_name = self._safe_filename(filename or "photo.jpg")
        self._ensure_image_extension(safe_name)

        image = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise PhotoTryOnError("Invalid image.")

        model = self._load_yolo_model()
        results = model.predict(image)
        if not results or results[0].boxes is None:
            raise PhotoTryOnError("No person detected.")

        result = results[0]
        if not self._contains_person(result):
            raise PhotoTryOnError("Uploaded image must contain a person.")
        if result.masks is None or not getattr(result.masks, "xy", None):
            raise PhotoTryOnError("Person detected but no segmentation mask was produced.")

        unique_name = f"{uuid.uuid4().hex}_{safe_name}"
        input_container = self._require_container(self.settings.photo_input_container, "photo input container")
        self.upload_blob_bytes(input_container, unique_name, content, content_type=self._guess_content_type(safe_name))

        segmented_bytes = self._build_segmented_image(result)
        seg_filename = f"{Path(unique_name).stem}_seg.png"
        segmentation_container = self._require_container(self.settings.photo_segmentation_container, "segmentation container")
        self.upload_blob_bytes(segmentation_container, seg_filename, segmented_bytes, content_type="image/png")

        height, width = image.shape[:2]
        return {
            "seg_filename": seg_filename,
            "original_width": int(width),
            "original_height": int(height),
        }

    def run_fit(
        self,
        *,
        seg_filename: str,
        garment_image_url: str,
        product_code: str,
        background_filename: str,
        original_width: int,
        original_height: int,
        metadata: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        self._require_blob_enabled()
        if not seg_filename:
            raise PhotoTryOnError("seg_filename is required.")
        if not garment_image_url:
            raise PhotoTryOnError("garment_image_url is required.")
        if not background_filename:
            raise PhotoTryOnError("background_filename is required.")
        if not self.settings.photo_catvton_api_url or not self.settings.photo_catvton_api_key:
            raise PhotoTryOnError("CatVTON API is not configured.")

        product_token = self._normalize_product_code(product_code) or self._infer_product_code_from_url(garment_image_url) or "product"
        cloth_type = product_token.split("_", 1)[0] if "_" in product_token else "upper"
        garment_blob_name = self._prepare_garment_blob(garment_image_url, product_token)

        segmentation_container = self._require_container(self.settings.photo_segmentation_container, "segmentation container")
        catvton_container = self._require_container(self.settings.photo_catvton_output_container, "CatVTON output container")
        payload = {
            "target_image_blob": f"{segmentation_container}/{self._safe_blob_name(seg_filename)}",
            "garment_image_blob": f"{self.settings.photo_input_container}/{garment_blob_name}",
            "cloth_type": cloth_type,
            "output_path": catvton_container,
        }

        try:
            response = httpx.post(
                self.settings.photo_catvton_api_url,
                headers={"x-api-key": self.settings.photo_catvton_api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=300.0,
            )
            response.raise_for_status()
            body = response.json()
        except Exception as exc:  # noqa: BLE001
            raise PhotoTryOnError(f"CatVTON request failed: {exc}") from exc

        result_file = str((body or {}).get("result_file") or "").strip()
        if not result_file:
            raise PhotoTryOnError("CatVTON returned no result file.")
        result_filename = self._filename_from_result(result_file)

        composite_filename = self._composite_with_background(
            result_filename=result_filename,
            background_filename=background_filename,
            original_width=original_width,
            original_height=original_height,
            metadata=metadata,
        )
        return {
            "result_file": composite_filename,
            "result_url": f"/v1/photo/results/catvton/{composite_filename}",
        }

    def run_qwen(
        self,
        *,
        result_file: str,
        azimuth: float,
        elevation: float,
        metadata: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        self._require_blob_enabled()
        if not result_file:
            raise PhotoTryOnError("result_file is required.")
        if not self.settings.photo_qwen_space_id:
            raise PhotoTryOnError("Qwen Space is not configured.")

        image_bytes, _ = self.get_catvton_result(result_file)
        output_path = self._generate_qwen_output(image_bytes, azimuth=azimuth, elevation=elevation)
        if not output_path.exists():
            raise PhotoTryOnError("Qwen output file was not created.")

        output_filename = f"{Path(self._filename_from_result(result_file)).stem}_3d.png"
        qwen_container = self._require_container(self.settings.photo_qwen_output_container, "Qwen output container")
        output_bytes = output_path.read_bytes()
        self.upload_blob_bytes(
            qwen_container,
            output_filename,
            output_bytes,
            content_type="image/png",
            metadata=metadata,
        )
        image_b64 = base64.b64encode(output_bytes).decode("ascii")
        return {
            "output_file": output_filename,
            "output_url": f"/v1/photo/results/qwen/{output_filename}",
            "image": f"data:image/png;base64,{image_b64}",
        }

    def download_blob_bytes(self, container: str, blob_name: str) -> tuple[bytes, str]:
        try:
            blob_client = self._container(container).get_blob_client(self._safe_blob_name(blob_name))
            properties = blob_client.get_blob_properties()
            payload = blob_client.download_blob().readall()
        except Exception as exc:  # noqa: BLE001
            raise PhotoTryOnError(f"Blob read failed: {exc}") from exc
        content_type = getattr(getattr(properties, "content_settings", None), "content_type", None) or self._guess_content_type(blob_name)
        return payload, content_type

    def upload_blob_bytes(
        self,
        container: str,
        blob_name: str,
        data: bytes,
        *,
        content_type: str,
        metadata: dict[str, str] | None = None,
    ) -> None:
        try:
            kwargs: dict[str, Any] = {
                "name": self._safe_blob_name(blob_name),
                "data": data,
                "overwrite": True,
                "content_settings": ContentSettings(
                    content_type=content_type or "application/octet-stream"
                ),
            }
            if metadata:
                kwargs["metadata"] = metadata
            self._container(container).upload_blob(**kwargs)
        except Exception as exc:  # noqa: BLE001
            raise PhotoTryOnError(f"Blob upload failed: {exc}") from exc

    def _prepare_garment_blob(self, garment_image_url: str, product_code: str) -> str:
        try:
            response = httpx.get(garment_image_url, timeout=30.0)
            response.raise_for_status()
            image_data = response.content
            content_type = response.headers.get("content-type") or "image/jpeg"
        except Exception as exc:  # noqa: BLE001
            raise PhotoTryOnError(f"Garment image download failed: {exc}") from exc

        product_token = product_code or "product"
        extension = ".png" if "png" in content_type.lower() else ".jpg"
        garment_blob_name = f"products/{product_token}/product_01{extension}"
        input_container = self._require_container(self.settings.photo_input_container, "photo input container")
        self.upload_blob_bytes(input_container, garment_blob_name, image_data, content_type=content_type)
        return garment_blob_name

    def _composite_with_background(
        self,
        *,
        result_filename: str,
        background_filename: str,
        original_width: int,
        original_height: int,
        metadata: dict[str, str] | None = None,
    ) -> str:
        catvton_bytes, _ = self.get_catvton_result(result_filename)
        background_bytes, _ = self.get_background_image(background_filename)

        catvton_img = cv2.imdecode(np.frombuffer(catvton_bytes, np.uint8), cv2.IMREAD_COLOR)
        background_img = cv2.imdecode(np.frombuffer(background_bytes, np.uint8), cv2.IMREAD_COLOR)
        if catvton_img is None:
            raise PhotoTryOnError("Failed to decode CatVTON result image.")
        if background_img is None:
            raise PhotoTryOnError("Failed to decode background image.")

        model = self._load_yolo_model()
        results = model.predict(catvton_img)
        if not results or results[0].masks is None or not getattr(results[0].masks, "xy", None):
            final_image = cv2.resize(catvton_img, (int(original_width), int(original_height)))
        else:
            contour = results[0].masks.xy[0].astype(np.int32).reshape((-1, 1, 2))
            mask = np.zeros(catvton_img.shape[:2], dtype=np.uint8)
            cv2.drawContours(mask, [contour], -1, 255, cv2.FILLED)
            background_resized = cv2.resize(background_img, (catvton_img.shape[1], catvton_img.shape[0]))
            mask_3ch = cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR) / 255.0
            composite = (catvton_img * mask_3ch + background_resized * (1 - mask_3ch)).astype(np.uint8)
            final_image = cv2.resize(composite, (int(original_width), int(original_height)))

        ok, buffer = cv2.imencode(".png", final_image)
        if not ok:
            raise PhotoTryOnError("Failed to encode composite image.")
        output_filename = f"{Path(result_filename).stem}_bg.png"
        catvton_container = self._require_container(self.settings.photo_catvton_output_container, "CatVTON output container")
        self.upload_blob_bytes(
            catvton_container,
            output_filename,
            buffer.tobytes(),
            content_type="image/png",
            metadata=metadata,
        )
        return output_filename

    def _generate_qwen_output(self, image_bytes: bytes, *, azimuth: float, elevation: float) -> Path:
        image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise PhotoTryOnError("Failed to decode Qwen input image.")

        orig_height, orig_width = image.shape[:2]
        max_dim = 1024
        if max(orig_height, orig_width) > max_dim:
            scale = max_dim / max(orig_height, orig_width)
            height = int(orig_height * scale)
            width = int(orig_width * scale)
        else:
            height = int(orig_height)
            width = int(orig_width)

        input_path = Path(tempfile.gettempdir()) / f"qwen_input_{uuid.uuid4().hex}.png"
        input_path.write_bytes(image_bytes)

        client, handle_file = self._get_qwen_client()
        try:
            result = client.predict(
                image=handle_file(str(input_path)),
                azimuth=float(azimuth),
                elevation=float(elevation),
                distance=1.0,
                height=height,
                width=width,
                api_name="/infer_camera_edit",
            )
        except Exception as exc:  # noqa: BLE001
            raise PhotoTryOnError(f"Qwen request failed: {exc}") from exc
        finally:
            try:
                input_path.unlink(missing_ok=True)
            except Exception:
                pass

        output_value = result[0] if isinstance(result, tuple) else result
        output_path = Path(str(output_value))
        if not output_path.exists():
            raise PhotoTryOnError("Qwen did not return a valid output file.")
        return output_path

    def _load_yolo_model(self):
        if self._yolo_model is not None:
            return self._yolo_model
        try:
            from ultralytics import YOLO
        except Exception as exc:  # noqa: BLE001
            raise PhotoTryOnError("Missing dependency: ultralytics. Install requirements again.") from exc

        model_filename = self.settings.photo_model_file_name or "yolov8n-seg.pt"
        local_model_path = self._model_dir / model_filename
        if local_model_path.exists():
            self._yolo_model = YOLO(str(local_model_path))
            return self._yolo_model

        model_container = str(self.settings.photo_model_container or "").strip()
        if model_container:
            try:
                model_bytes, _ = self.download_blob_bytes(model_container, model_filename)
                local_model_path.write_bytes(model_bytes)
                self._yolo_model = YOLO(str(local_model_path))
                return self._yolo_model
            except Exception:
                pass

        self._yolo_model = YOLO(model_filename)
        return self._yolo_model

    def _get_qwen_client(self):
        if self._qwen_client is not None and self._gradio_handle_file is not None:
            return self._qwen_client, self._gradio_handle_file
        try:
            from gradio_client import Client, handle_file
        except Exception as exc:  # noqa: BLE001
            raise PhotoTryOnError("Missing dependency: gradio-client. Install requirements again.") from exc

        timeout_seconds = float(max(30, int(self.settings.photo_qwen_http_timeout_sec or 180)))
        kwargs: dict[str, Any] = {
            "verbose": False,
            "analytics_enabled": False,
            "httpx_kwargs": {
                "timeout": httpx.Timeout(
                    timeout=timeout_seconds,
                    connect=min(30.0, timeout_seconds),
                    read=timeout_seconds,
                    write=timeout_seconds,
                    pool=timeout_seconds,
                ),
            },
        }
        if self.settings.photo_hf_token:
            kwargs["token"] = self.settings.photo_hf_token
        attempts = max(1, int(self.settings.photo_qwen_init_retries or 2))
        last_exc: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                self._qwen_client = Client(self.settings.photo_qwen_space_id, **kwargs)
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt < attempts:
                    time.sleep(min(2.0, float(attempt)))
                    continue
        if self._qwen_client is None:
            raise PhotoTryOnError(
                f"Qwen client init failed after {attempts} attempt(s): {last_exc or 'unknown error'}"
            ) from last_exc
        self._gradio_handle_file = handle_file
        return self._qwen_client, self._gradio_handle_file

    def _container(self, container: str):
        self._require_blob_enabled()
        if self._blob_service is None:
            self._blob_service = BlobServiceClient.from_connection_string(self.settings.photo_storage_connection_string)
        return self._blob_service.get_container_client(container)

    def _require_blob_enabled(self) -> None:
        if not self.settings.photo_storage_connection_string:
            raise PhotoTryOnError("Photo storage connection is not configured.")

    @staticmethod
    def _filename_from_result(value: str) -> str:
        raw = str(value or "").strip()
        if not raw:
            return ""
        if "://" not in raw:
            return Path(raw).name
        return Path(raw.split("?", 1)[0]).name

    @staticmethod
    def _safe_filename(filename: str) -> str:
        return Path(str(filename or "upload.jpg")).name

    @staticmethod
    def _safe_blob_name(blob_name: str) -> str:
        return str(blob_name or "").strip().lstrip("/")

    @classmethod
    def _is_image_name(cls, filename: str) -> bool:
        return Path(str(filename or "").lower()).suffix in cls._IMAGE_EXTENSIONS

    @classmethod
    def _ensure_image_extension(cls, filename: str) -> None:
        if not cls._is_image_name(filename):
            raise PhotoTryOnError("Only image files are supported (JPEG, JPG, PNG, GIF, WebP, BMP, TIFF).")

    @staticmethod
    def _guess_content_type(filename: str) -> str:
        return mimetypes.guess_type(str(filename or ""))[0] or "application/octet-stream"

    @staticmethod
    def _normalize_product_code(product_code: str) -> str:
        raw = str(product_code or "").strip()
        if not raw:
            return ""
        return "".join(ch if ch.isalnum() or ch in {"_", "-"} else "-" for ch in raw).strip("-").lower()

    @staticmethod
    def _infer_product_code_from_url(url: str) -> str:
        parts = [part for part in str(url or "").split("/") if part]
        if len(parts) < 2:
            return ""
        candidate = parts[-2]
        return "".join(ch if ch.isalnum() or ch in {"_", "-"} else "-" for ch in candidate).strip("-").lower()

    @staticmethod
    def _contains_person(result: Any) -> bool:
        boxes = getattr(result, "boxes", None)
        names = getattr(result, "names", {}) or {}
        if boxes is None or getattr(boxes, "cls", None) is None:
            return False
        for cls_value in boxes.cls:
            try:
                label = str(names[int(cls_value)])
            except Exception:
                continue
            if label == "person":
                return True
        return False

    @staticmethod
    def _build_segmented_image(result: Any) -> bytes:
        image = result.orig_img
        contour = result.masks.xy[0].astype(np.int32).reshape((-1, 1, 2))
        mask = np.zeros(image.shape[:2], dtype=np.uint8)
        cv2.drawContours(mask, [contour], -1, 255, cv2.FILLED)
        segmented = np.where(mask[:, :, None] == 255, image, 255).astype(np.uint8)
        ok, buffer = cv2.imencode(".png", segmented)
        if not ok:
            raise PhotoTryOnError("Failed to encode segmentation result.")
        return buffer.tobytes()

    @staticmethod
    def _require_container(value: str, label: str) -> str:
        container = str(value or "").strip().strip("/")
        if not container:
            raise PhotoTryOnError(f"Missing {label} configuration.")
        return container
