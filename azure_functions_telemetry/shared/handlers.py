from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError

from .blob_metadata import BlobMetadataService
from .config import TelemetrySettings, get_settings
from .database import SqlRepository
from .eventhub import EventHubPublisher
from .image_utils import image_dimensions
from .models import BlobAssetRecord, CanonicalEvent, CollectUiEventRequest, Language, OpsAlertRecord
from .webhook import WebhookNotifier


class TelemetryHandlers:
    def __init__(
        self,
        *,
        settings: TelemetrySettings,
        repository: SqlRepository,
        publisher: EventHubPublisher,
        webhook_notifier: WebhookNotifier,
        blob_metadata_service: BlobMetadataService | None = None,
    ) -> None:
        self._settings = settings
        self._repository = repository
        self._publisher = publisher
        self._webhook_notifier = webhook_notifier
        self._blob_metadata_service = blob_metadata_service or BlobMetadataService(
            settings.storage_connection_string
        )

    def collect_ui_event(self, payload: dict) -> dict:
        request = CollectUiEventRequest.model_validate(payload)
        event = request.to_canonical_event(default_locale=self._settings.default_locale)
        stored = self._repository.upsert_raw_event(event, ingestion_source="http_trigger")
        published = self._publisher.publish_event(event)
        return {
            "status": "accepted",
            "event_id": str(event.event_id),
            "trace_id": str(event.trace_id),
            "request_id": event.request_id,
            "stored": stored,
            "published": published,
        }

    def handle_model_event_blob(self, *, blob_name: str, payload: bytes) -> dict:
        event = CanonicalEvent.model_validate_json(payload)
        stored = self._repository.upsert_raw_event(event, ingestion_source="blob_trigger:fitting_logs")
        published = self._publisher.publish_event(event)
        return {
            "status": "processed",
            "blob_name": blob_name,
            "event_id": str(event.event_id),
            "stored": stored,
            "published": published,
        }

    def handle_style_upload_blob(
        self,
        *,
        container_name: str,
        blob_name: str,
        payload: bytes,
    ) -> dict:
        record, event = self._build_blob_asset_event(
            container_name=container_name,
            blob_name=blob_name,
            payload=payload,
            asset_type="style_upload",
            event_name="fs.fit.style_upload_completed",
            stage="style_upload",
        )
        asset_inserted = self._repository.upsert_blob_asset(record)
        event_inserted = self._repository.upsert_raw_event(
            event,
            ingestion_source="blob_trigger:style_upload",
        )
        published = self._publisher.publish_event(event)
        return {
            "status": "processed",
            "asset_inserted": asset_inserted,
            "event_inserted": event_inserted,
            "published": published,
            "asset_key": record.asset_key,
            "event_id": str(event.event_id),
        }

    def handle_tryon_blob(
        self,
        *,
        container_name: str,
        blob_name: str,
        payload: bytes,
        stage: str,
    ) -> dict:
        if stage == "catvton" and not str(blob_name or "").lower().endswith("_bg.png"):
            return {
                "status": "skipped",
                "reason": "intermediate_catvton_blob",
                "blob_name": blob_name,
            }
        asset_type = "tryon_qwen_result" if stage == "qwen" else "tryon_catvton_result"
        record, event = self._build_blob_asset_event(
            container_name=container_name,
            blob_name=blob_name,
            payload=payload,
            asset_type=asset_type,
            event_name="fs.fit.tryon_completed",
            stage=stage,
        )
        asset_inserted = self._repository.upsert_blob_asset(record)
        event_inserted = self._repository.upsert_raw_event(
            event,
            ingestion_source=f"blob_trigger:tryon_{stage}",
        )
        published = self._publisher.publish_event(event)
        return {
            "status": "processed",
            "asset_inserted": asset_inserted,
            "event_inserted": event_inserted,
            "published": published,
            "asset_key": record.asset_key,
            "event_id": str(event.event_id),
        }

    def run_ops_summary(self, *, now_utc: datetime | None = None) -> dict:
        now_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
        recent_window_start = now_utc - timedelta(minutes=5)
        metrics = self._repository.fetch_recent_metrics(since_utc=recent_window_start)
        style_score_samples = self._repository.count_style_score_events(since_utc=recent_window_start)
        aggregate = _aggregate_metrics(metrics)

        created_alerts: list[dict] = []
        if aggregate["avg_latency_ms"] is not None and aggregate["avg_latency_ms"] > self._settings.latency_alert_threshold_ms:
            created_alerts.append(
                self._create_ops_alert(
                    alert_type="latency_high",
                    window_end_utc=aggregate["window_end_utc"] or now_utc,
                    severity="high",
                    message=(
                        f"5-minute average latency {aggregate['avg_latency_ms']:.1f}ms exceeded "
                        f"{self._settings.latency_alert_threshold_ms:.1f}ms"
                    ),
                )
            )
        if aggregate["error_rate"] > self._settings.error_rate_alert_threshold:
            created_alerts.append(
                self._create_ops_alert(
                    alert_type="error_rate_high",
                    window_end_utc=aggregate["window_end_utc"] or now_utc,
                    severity="high",
                    message=(
                        f"5-minute error rate {aggregate['error_rate']:.2f}% exceeded "
                        f"{self._settings.error_rate_alert_threshold:.2f}%"
                    ),
                )
            )
        if (
            aggregate["avg_style_score"] is not None
            and style_score_samples >= self._settings.style_score_min_samples
            and aggregate["avg_style_score"] < self._settings.style_score_alert_threshold
        ):
            created_alerts.append(
                self._create_ops_alert(
                    alert_type="style_score_low",
                    window_end_utc=aggregate["window_end_utc"] or now_utc,
                    severity="medium",
                    message=(
                        f"5-minute average style score {aggregate['avg_style_score']:.2f} fell below "
                        f"{self._settings.style_score_alert_threshold:.2f} with "
                        f"{style_score_samples} samples"
                    ),
                )
            )

        local_tz = _resolve_timezone(self._settings.ops_timezone)
        local_now = now_utc.astimezone(local_tz)
        daily_summary = None
        deleted_raw_events = 0
        if local_now.hour == 0:
            summary_date_local = local_now.date() - timedelta(days=1)
            daily_summary = self._build_daily_summary(summary_date_local, local_tz)
            self._repository.upsert_daily_summary(
                summary_date=summary_date_local,
                summary_json=daily_summary,
            )
            deleted_raw_events = self._repository.delete_raw_events_older_than(
                cutoff_utc=now_utc - timedelta(days=self._settings.raw_event_retention_days)
            )

        return {
            "status": "completed",
            "alerts_created": created_alerts,
            "metrics_checked": len(metrics),
            "style_score_samples": style_score_samples,
            "daily_summary": daily_summary,
            "deleted_raw_events": deleted_raw_events,
        }

    def _build_blob_asset_event(
        self,
        *,
        container_name: str,
        blob_name: str,
        payload: bytes,
        asset_type: str,
        event_name: str,
        stage: str,
    ) -> tuple[BlobAssetRecord, CanonicalEvent]:
        properties = self._blob_metadata_service.get_blob_metadata(container_name, blob_name)
        metadata = dict(properties.metadata) if properties is not None else {}
        content_type = (
            properties.content_type
            if properties is not None and properties.content_type
            else "application/octet-stream"
        )
        byte_size = int(properties.byte_size if properties is not None else len(payload))
        width, height = image_dimensions(payload)
        created_at_utc = datetime.now(timezone.utc)

        record = BlobAssetRecord(
            asset_key=f"{container_name}/{blob_name}",
            asset_type=asset_type,
            container_name=container_name,
            blob_name=blob_name,
            content_type=content_type,
            byte_size=byte_size,
            width=width,
            height=height,
            created_at_utc=created_at_utc,
            request_id=_metadata_value(metadata, "request_id"),
            trace_id=_metadata_value(metadata, "trace_id"),
            session_id=_metadata_value(metadata, "session_id"),
            metadata_json=json.dumps(metadata, ensure_ascii=False, sort_keys=True),
        )

        event_payload = {
            "asset_type": asset_type,
            "stage": stage,
            "container_name": container_name,
            "blob_name": blob_name,
            "content_type": content_type,
            "byte_size": byte_size,
            "width": width,
            "height": height,
        }
        page = _metadata_value(metadata, "page")
        selected_product_code = _metadata_value(metadata, "selected_product_code")
        if page:
            event_payload["page"] = page
        if selected_product_code:
            event_payload["selected_product_code"] = selected_product_code

        event = CanonicalEvent(
            event_id=uuid4(),
            event_name=event_name,
            event_version=1,
            occurred_at=created_at_utc,
            received_at=created_at_utc,
            trace_id=_parse_uuid(_metadata_value(metadata, "trace_id")),
            request_id=_metadata_value(metadata, "request_id") or uuid4().hex,
            user_id=_metadata_value(metadata, "user_id"),
            anonymous_id=_metadata_value(metadata, "anonymous_id"),
            session_id=_metadata_value(metadata, "session_id"),
            platform=_metadata_value(metadata, "platform") or "web",
            app_version=_metadata_value(metadata, "app_version"),
            locale=_metadata_value(metadata, "locale") or self._settings.default_locale,
            language=_parse_language(_metadata_value(metadata, "language")),
            payload=event_payload,
        )
        return record, event

    def _create_ops_alert(
        self,
        *,
        alert_type: str,
        window_end_utc: datetime,
        severity: str,
        message: str,
    ) -> dict:
        if self._repository.alert_exists(alert_type=alert_type, window_end_utc=window_end_utc):
            return {
                "alert_type": alert_type,
                "window_end_utc": window_end_utc.isoformat(),
                "created": False,
                "status": "duplicate",
            }
        sent_at = datetime.now(timezone.utc)
        payload = {
            "alert_type": alert_type,
            "window_end_utc": window_end_utc.isoformat(),
            "severity": severity,
            "message": message,
        }
        sent = self._webhook_notifier.send(payload)
        record = OpsAlertRecord(
            alert_id=uuid4().hex,
            alert_type=alert_type,
            window_end_utc=window_end_utc,
            severity=severity,
            message=message,
            sent_at_utc=sent_at if sent else None,
            status="sent" if sent else "queued",
        )
        self._repository.insert_ops_alert(record)
        return {
            "alert_type": alert_type,
            "window_end_utc": window_end_utc.isoformat(),
            "created": True,
            "status": record.status,
        }

    def _build_daily_summary(self, summary_date_local, local_tz: ZoneInfo) -> dict:
        start_local = datetime.combine(summary_date_local, datetime.min.time(), tzinfo=local_tz)
        end_local = start_local + timedelta(days=1)
        start_utc = start_local.astimezone(timezone.utc)
        end_utc = end_local.astimezone(timezone.utc)
        rows = self._repository.fetch_raw_events_between(start_utc=start_utc, end_utc=end_utc)
        domain_counts: dict[str, int] = {}
        style_scores: list[float] = []
        for row in rows:
            domain = str(row["event_domain"] or "")
            domain_counts[domain] = domain_counts.get(domain, 0) + 1
            if row["event_name"] == "fs.fit.style_scored":
                value = row["payload"].get("style_score")
                try:
                    style_scores.append(float(value))
                except (TypeError, ValueError):
                    continue
        return {
            "summary_date": summary_date_local.isoformat(),
            "events_total": len(rows),
            "domain_counts": domain_counts,
            "avg_style_score": (sum(style_scores) / len(style_scores)) if style_scores else None,
            "alerts_total": self._repository.count_alerts_between(start_utc=start_utc, end_utc=end_utc),
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        }


_HANDLERS: TelemetryHandlers | None = None


def build_handlers() -> TelemetryHandlers:
    global _HANDLERS
    if _HANDLERS is None:
        settings = get_settings()
        _HANDLERS = TelemetryHandlers(
            settings=settings,
            repository=SqlRepository(settings),
            publisher=EventHubPublisher(settings),
            webhook_notifier=WebhookNotifier(settings.ops_alert_webhook_url),
            blob_metadata_service=BlobMetadataService(settings.storage_connection_string),
        )
    return _HANDLERS


def validation_error_payload(exc: ValidationError) -> dict:
    return {
        "status": "validation_failed",
        "errors": exc.errors(include_url=False),
    }


def _aggregate_metrics(metrics: list) -> dict:
    if not metrics:
        return {
            "window_end_utc": None,
            "request_count": 0,
            "error_count": 0,
            "error_rate": 0.0,
            "avg_latency_ms": None,
            "avg_style_score": None,
        }
    request_count = sum(item.request_count for item in metrics)
    error_count = sum(item.error_count for item in metrics)
    latency_weight = sum(
        item.request_count
        for item in metrics
        if item.avg_latency_ms is not None and item.request_count > 0
    )
    weighted_latency = sum(
        float(item.avg_latency_ms or 0.0) * item.request_count
        for item in metrics
        if item.avg_latency_ms is not None and item.request_count > 0
    )
    style_score_values = [float(item.avg_style_score) for item in metrics if item.avg_style_score is not None]
    return {
        "window_end_utc": max(item.window_end_utc for item in metrics),
        "request_count": request_count,
        "error_count": error_count,
        "error_rate": (float(error_count) / float(request_count) * 100.0) if request_count else 0.0,
        "avg_latency_ms": (weighted_latency / latency_weight) if latency_weight else None,
        "avg_style_score": (sum(style_score_values) / len(style_score_values)) if style_score_values else None,
    }


def _metadata_value(metadata: dict[str, str], key: str) -> str | None:
    value = str(metadata.get(key, "") or "").strip()
    return value or None


def _parse_uuid(raw_value: str | None) -> UUID:
    try:
        return UUID(str(raw_value or "").strip())
    except (ValueError, AttributeError, TypeError):
        return uuid4()


def _parse_language(raw_value: str | None) -> Language | None:
    value = str(raw_value or "").strip().lower()
    if not value:
        return None
    try:
        return Language(value)
    except ValueError:
        return Language.unknown


def _resolve_timezone(timezone_name: str):
    normalized = str(timezone_name or "").strip() or "UTC"
    try:
        return ZoneInfo(normalized)
    except ZoneInfoNotFoundError:
        if normalized == "Asia/Seoul":
            return timezone(timedelta(hours=9), name="KST")
        return timezone.utc
