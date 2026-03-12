from __future__ import annotations

import csv
import json
import random
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_DNS, uuid5


UTC = timezone.utc
KST = timezone(timedelta(hours=9), name="KST")
SEED = 20260309
START_UTC = datetime(2026, 3, 9, 0, 0, tzinfo=UTC)
DURATION_MINUTES = 180
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "sample_data" / "powerbi_dummy"

PRODUCT_CODES = [
    "upper_001",
    "upper_005",
    "outer_011",
    "dress_003",
    "pants_002",
    "skirt_004",
]
ROUTED_INTENTS = ["chat", "style", "recommend", "hybrid"]
BODY_SHAPES = ["rectangle", "triangle", "inverted_triangle", "hourglass"]
FACE_SHAPES = ["oval", "round", "square", "heart"]
EMOTIONS = ["neutral", "happy", "focused", "surprised"]


def iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def iso_kst(value: datetime) -> str:
    return value.astimezone(KST).replace(microsecond=0).isoformat()


def event_domain(event_name: str) -> str:
    parts = str(event_name or "").split(".")
    if len(parts) >= 2:
        return f"{parts[0]}.{parts[1]}"
    return str(event_name or "")


def payload_number(payload: dict[str, Any], key: str) -> float | None:
    value = payload.get(key)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def payload_text(payload: dict[str, Any], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def round_or_none(value: float | None, digits: int = 3) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


class IdFactory:
    def __init__(self) -> None:
        self._counters: dict[str, int] = defaultdict(int)

    def next_text(self, prefix: str) -> str:
        self._counters[prefix] += 1
        return f"{prefix}-{self._counters[prefix]:06d}"

    def next_uuid(self, prefix: str) -> str:
        self._counters[prefix] += 1
        return str(uuid5(NAMESPACE_DNS, f"{prefix}:{self._counters[prefix]}"))

    def next_session(self, prefix: str) -> str:
        key = f"session:{prefix}"
        self._counters[key] += 1
        return f"{prefix}-sess-{self._counters[key]:05d}"


class SampleDataset:
    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.ids = IdFactory()
        self.events: list[dict[str, Any]] = []
        self.blob_assets: list[dict[str, Any]] = []

    def add_event(
        self,
        *,
        event_name: str,
        occurred_at: datetime,
        request_id: str,
        trace_id: str,
        session_id: str,
        payload: dict[str, Any],
        page: str | None = None,
        selected_product_code: str | None = None,
        ingestion_source: str,
        user_id: str | None = None,
        anonymous_id: str | None = None,
        locale: str = "ko-KR",
        language: str = "ko",
        platform: str = "web",
    ) -> None:
        full_payload = dict(payload)
        if page:
            full_payload.setdefault("page", page)
        if selected_product_code:
            full_payload.setdefault("selected_product_code", selected_product_code)

        received_at = occurred_at + timedelta(milliseconds=self.rng.randint(40, 2200))
        created_at = received_at + timedelta(milliseconds=self.rng.randint(10, 150))

        self.events.append(
            {
                "event_id": self.ids.next_uuid("event"),
                "event_name": event_name,
                "event_domain": event_domain(event_name),
                "occurred_at_dt": occurred_at.astimezone(UTC),
                "occurred_at_utc": iso_utc(occurred_at),
                "received_at_utc": iso_utc(received_at),
                "request_id": request_id,
                "trace_id": trace_id,
                "session_id": session_id,
                "user_id": user_id,
                "anonymous_id": anonymous_id or f"anon-{session_id}",
                "platform": platform,
                "locale": locale,
                "language": language,
                "page": page,
                "selected_product_code": selected_product_code,
                "payload": full_payload,
                "payload_json": json.dumps(full_payload, ensure_ascii=False, sort_keys=True),
                "ingestion_source": ingestion_source,
                "created_at_utc": iso_utc(created_at),
            }
        )

    def add_blob_asset(
        self,
        *,
        container_name: str,
        blob_name: str,
        asset_type: str,
        created_at: datetime,
        request_id: str,
        trace_id: str,
        session_id: str,
        width: int,
        height: int,
        page: str | None = None,
        selected_product_code: str | None = None,
    ) -> None:
        metadata = {
            key: value
            for key, value in {
                "request_id": request_id,
                "trace_id": trace_id,
                "session_id": session_id,
                "page": page,
                "selected_product_code": selected_product_code,
                "platform": "web",
                "locale": "ko-KR",
                "language": "ko",
                "asset_type": asset_type,
            }.items()
            if value
        }
        self.blob_assets.append(
            {
                "asset_key": f"{container_name}/{blob_name}",
                "asset_type": asset_type,
                "container_name": container_name,
                "blob_name": blob_name,
                "content_type": "image/png",
                "byte_size": self.rng.randint(120_000, 720_000),
                "width": width,
                "height": height,
                "created_at_utc": iso_utc(created_at),
                "request_id": request_id,
                "trace_id": trace_id,
                "session_id": session_id,
                "metadata_json": json.dumps(metadata, ensure_ascii=False, sort_keys=True),
            }
        )

    def emit_shop_activity(self, minute_start: datetime, minute_index: int) -> None:
        traffic_boost = 1.0 + (0.15 if minute_index >= 120 else 0.0)
        page_views = max(2, int(round((5 + self.rng.uniform(-1.5, 2.5)) * traffic_boost)))
        product_views = max(1, int(round((3 + self.rng.uniform(-1.0, 1.5)) * traffic_boost)))

        for idx in range(page_views):
            event_at = minute_start + timedelta(seconds=5 + idx * 5 + self.rng.randint(0, 3))
            session_id = self.ids.next_session("shop")
            request_id = self.ids.next_text("req")
            trace_id = self.ids.next_uuid("trace")
            page = "catalog" if self.rng.random() < 0.7 else "detail"
            product_code = self.rng.choice(PRODUCT_CODES) if page == "detail" else None
            self.add_event(
                event_name="fs.shop.page_viewed",
                occurred_at=event_at,
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                page=page,
                selected_product_code=product_code,
                payload={
                    "source_url": "ui/index.html" if page == "catalog" else "ui/detail.html",
                    "referrer": self.rng.choice(["direct", "catalog", "fitmate", "campaign_a"]),
                },
                ingestion_source="http_collect:ui",
            )

        for idx in range(product_views):
            event_at = minute_start + timedelta(seconds=22 + idx * 7 + self.rng.randint(0, 4))
            session_id = self.ids.next_session("shop")
            request_id = self.ids.next_text("req")
            trace_id = self.ids.next_uuid("trace")
            product_code = self.rng.choice(PRODUCT_CODES)
            self.add_event(
                event_name="fs.shop.product_viewed",
                occurred_at=event_at,
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                page="detail",
                selected_product_code=product_code,
                payload={
                    "source_url": "ui/detail.html",
                    "price_band": self.rng.choice(["entry", "mid", "premium"]),
                },
                ingestion_source="http_collect:ui",
            )

    def emit_chat_flow(self, event_at: datetime, *, high_latency: bool = False) -> None:
        session_id = self.ids.next_session("chat")
        request_id = self.ids.next_text("req")
        trace_id = self.ids.next_uuid("trace")
        selected_product_code = self.rng.choice(PRODUCT_CODES) if self.rng.random() < 0.35 else None
        latency_ms = self.rng.uniform(2600, 4200) if high_latency else self.rng.uniform(550, 1250)
        tokens_in = self.rng.randint(20, 120)
        tokens_out = self.rng.randint(40, 180)

        self.add_event(
            event_name="fs.chat.session_started",
            occurred_at=event_at,
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={"entry_point": "poc", "session_created": True},
            ingestion_source="blob_trigger:fitting_logs",
        )
        self.add_event(
            event_name="fs.chat.user_message_sent",
            occurred_at=event_at + timedelta(seconds=2),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={"message_length": self.rng.randint(18, 96), "intent": "poc"},
            ingestion_source="blob_trigger:fitting_logs",
        )
        self.add_event(
            event_name="fs.ai.generation_started",
            occurred_at=event_at + timedelta(seconds=3),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={"provider": "azure_openai", "model_or_deployment": "gpt-4o-mini"},
            ingestion_source="blob_trigger:fitting_logs",
        )
        self.add_event(
            event_name="fs.ai.generation_succeeded",
            occurred_at=event_at + timedelta(seconds=5),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={
                "provider": "azure_openai",
                "model_or_deployment": "gpt-4o-mini",
                "latency_ms": round(latency_ms, 3),
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
            },
            ingestion_source="blob_trigger:fitting_logs",
        )
        self.add_event(
            event_name="fs.chat.assistant_message_received",
            occurred_at=event_at + timedelta(seconds=7),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={"reply_length": self.rng.randint(60, 260)},
            ingestion_source="blob_trigger:fitting_logs",
        )

    def emit_style_flow(self, event_at: datetime, *, low_score: bool = False) -> None:
        session_id = self.ids.next_session("style")
        request_id = self.ids.next_text("req")
        trace_id = self.ids.next_uuid("trace")
        selected_product_code = self.rng.choice(PRODUCT_CODES)
        width = self.rng.choice([720, 768, 832, 960])
        height = self.rng.choice([960, 1024, 1280])
        style_score = self.rng.uniform(3.9, 4.9) if low_score else self.rng.uniform(6.7, 9.1)
        confidence = self.rng.uniform(0.58, 0.74) if low_score else self.rng.uniform(0.78, 0.95)
        latency_ms = self.rng.uniform(1200, 2400) if low_score else self.rng.uniform(750, 1700)
        image_count = 1 if self.rng.random() < 0.7 else 2
        image_types = ["user_outfit"] if image_count == 1 else ["user_outfit", "product"]
        upload_blob = f"assistant/style_uploads/style_{session_id}_{request_id}.png"

        self.add_blob_asset(
            container_name="aibody-artifacts",
            blob_name=upload_blob,
            asset_type="style_upload",
            created_at=event_at,
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            width=width,
            height=height,
            page="fitmate",
            selected_product_code=selected_product_code,
        )
        self.add_event(
            event_name="fs.fit.style_upload_completed",
            occurred_at=event_at,
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={
                "asset_type": "style_upload",
                "stage": "style_upload",
                "container_name": "aibody-artifacts",
                "blob_name": upload_blob,
                "content_type": "image/png",
                "byte_size": self.rng.randint(120_000, 420_000),
                "width": width,
                "height": height,
            },
            ingestion_source="blob_trigger:style_upload",
        )
        self.add_event(
            event_name="fs.chat.session_started",
            occurred_at=event_at + timedelta(seconds=2),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={"entry_point": "style_eval", "session_created": True},
            ingestion_source="blob_trigger:fitting_logs",
        )
        self.add_event(
            event_name="fs.chat.user_message_sent",
            occurred_at=event_at + timedelta(seconds=4),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={"message_length": self.rng.randint(24, 96), "intent": "style_eval"},
            ingestion_source="blob_trigger:fitting_logs",
        )
        self.add_event(
            event_name="fs.ai.generation_started",
            occurred_at=event_at + timedelta(seconds=6),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={
                "provider": "azure_openai",
                "model_or_deployment": "gpt-4o-mini",
                "has_images": True,
                "image_count": image_count,
            },
            ingestion_source="blob_trigger:fitting_logs",
        )
        self.add_event(
            event_name="fs.ai.generation_succeeded",
            occurred_at=event_at + timedelta(seconds=9),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={
                "provider": "azure_openai",
                "model_or_deployment": "gpt-4o-mini",
                "latency_ms": round(latency_ms, 3),
                "tokens_in": self.rng.randint(380, 1200),
                "tokens_out": self.rng.randint(180, 560),
            },
            ingestion_source="blob_trigger:fitting_logs",
        )
        self.add_event(
            event_name="fs.chat.assistant_message_received",
            occurred_at=event_at + timedelta(seconds=11),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={"reply_length": self.rng.randint(120, 420)},
            ingestion_source="blob_trigger:fitting_logs",
        )
        self.add_event(
            event_name="fs.fit.style_scored",
            occurred_at=event_at + timedelta(seconds=13),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={
                "style_score": round(style_score, 3),
                "image_types_present": image_types,
                "minimal_change_action": self.rng.choice(
                    ["swap_outer", "tuck_in", "change_bottom", "add_accessory"]
                ),
                "confidence": round(confidence, 3),
            },
            ingestion_source="blob_trigger:fitting_logs",
        )

    def emit_orchestrate_flow(self, event_at: datetime, *, incident: bool = False) -> None:
        session_id = self.ids.next_session("orch")
        request_id = self.ids.next_text("req")
        trace_id = self.ids.next_uuid("trace")
        selected_product_code = self.rng.choice(PRODUCT_CODES) if self.rng.random() < 0.7 else None

        if incident:
            routed_intent = self.rng.choices(ROUTED_INTENTS, weights=[10, 10, 15, 65], k=1)[0]
        else:
            routed_intent = self.rng.choices(ROUTED_INTENTS, weights=[20, 15, 15, 50], k=1)[0]

        self.add_event(
            event_name="fs.chat.intent_routed",
            occurred_at=event_at,
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={
                "routed_intent": routed_intent,
                "has_image": routed_intent in {"style", "hybrid"},
                "image_roles": ["user_outfit"] if routed_intent in {"style", "hybrid"} else [],
                "top_k": self.rng.randint(3, 5),
                "mode": self.rng.choice(["single", "overall", "outfit"]),
                "extracted_filter_keys": self.rng.sample(
                    ["season", "occasion", "category", "tone"],
                    k=self.rng.randint(1, 3),
                ),
            },
            ingestion_source="blob_trigger:fitting_logs",
        )

        if routed_intent != "hybrid":
            return

        top_k = self.rng.randint(3, 5)
        self.add_event(
            event_name="fs.chat.hybrid_started",
            occurred_at=event_at + timedelta(seconds=2),
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="fitmate",
            selected_product_code=selected_product_code,
            payload={
                "routed_intent": "hybrid",
                "has_image": True,
                "image_roles": ["user_outfit"],
                "top_k": top_k,
                "mode": self.rng.choice(["single", "overall", "outfit"]),
                "extracted_filter_keys": self.rng.sample(
                    ["season", "occasion", "category", "tone"],
                    k=self.rng.randint(1, 3),
                ),
            },
            ingestion_source="blob_trigger:fitting_logs",
        )

        success_rate = 0.55 if incident else 0.86
        if self.rng.random() < success_rate:
            recommendation_hit_count = self.rng.randint(1, 5)
            self.add_event(
                event_name="fs.chat.hybrid_succeeded",
                occurred_at=event_at + timedelta(seconds=10),
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                page="fitmate",
                selected_product_code=selected_product_code,
                payload={
                    "latency_ms": round(
                        self.rng.uniform(2800, 5200) if incident else self.rng.uniform(900, 1700),
                        3,
                    ),
                    "style_score": round(self.rng.uniform(6.4, 8.8), 3),
                    "recommendation_hit_count": recommendation_hit_count,
                    "top_k": top_k,
                    "mode": self.rng.choice(["single", "overall", "outfit"]),
                },
                ingestion_source="blob_trigger:fitting_logs",
            )
            if self.rng.random() < 0.48:
                clicked_product = self.rng.choice(PRODUCT_CODES)
                self.add_event(
                    event_name="fs.shop.recommendation_clicked",
                    occurred_at=event_at + timedelta(seconds=22),
                    request_id=self.ids.next_text("req"),
                    trace_id=self.ids.next_uuid("trace"),
                    session_id=session_id,
                    page="fitmate",
                    selected_product_code=clicked_product,
                    payload={
                        "recommendation_name": f"Look {clicked_product[-3:]}",
                        "reason": self.rng.choice(
                            [
                                "Matches body balance and tone",
                                "Works with uploaded outfit silhouette",
                                "High style score and similar preference cluster",
                            ]
                        ),
                    },
                    ingestion_source="http_collect:ui",
                )
        else:
            self.add_event(
                event_name="fs.chat.hybrid_failed",
                occurred_at=event_at + timedelta(seconds=11),
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                page="fitmate",
                selected_product_code=selected_product_code,
                payload={
                    "latency_ms": round(self.rng.uniform(3000, 5400), 3),
                    "error_type": self.rng.choice(
                        ["AssistantTimeout", "RecommendationBackendError", "StyleValidationError"]
                    ),
                    "top_k": top_k,
                    "mode": self.rng.choice(["single", "overall", "outfit"]),
                },
                ingestion_source="blob_trigger:fitting_logs",
            )

    def emit_tryon_flow(self, event_at: datetime, *, minute_index: int) -> None:
        session_id = self.ids.next_session("tryon")
        request_id = self.ids.next_text("req")
        trace_id = self.ids.next_uuid("trace")
        product_code = self.rng.choice(PRODUCT_CODES)

        self.add_event(
            event_name="fs.fit.tryon_started",
            occurred_at=event_at,
            request_id=request_id,
            trace_id=trace_id,
            session_id=session_id,
            page="detail",
            selected_product_code=product_code,
            payload={
                "stage": "catvton",
                "seg_filename": f"seg_{session_id}.png",
                "background_filename": f"bg_{session_id}.png",
            },
            ingestion_source="http_collect:ui",
        )

        success_rate = 0.72 if 95 <= minute_index <= 105 else 0.88
        if self.rng.random() < success_rate:
            stage = "qwen" if self.rng.random() < 0.65 else "catvton"
            container_name = "qwenoutput" if stage == "qwen" else "catvtonoutput"
            blob_name = f"tryon_{session_id}_{stage}_result_bg.png"
            width = self.rng.choice([768, 832, 1024])
            height = self.rng.choice([1024, 1280, 1536])
            asset_type = "tryon_qwen_result" if stage == "qwen" else "tryon_catvton_result"
            self.add_blob_asset(
                container_name=container_name,
                blob_name=blob_name,
                asset_type=asset_type,
                created_at=event_at + timedelta(seconds=16),
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                width=width,
                height=height,
                page="detail",
                selected_product_code=product_code,
            )
            self.add_event(
                event_name="fs.fit.tryon_completed",
                occurred_at=event_at + timedelta(seconds=16),
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                page="detail",
                selected_product_code=product_code,
                payload={
                    "asset_type": asset_type,
                    "stage": stage,
                    "container_name": container_name,
                    "blob_name": blob_name,
                    "content_type": "image/png",
                    "byte_size": self.rng.randint(180_000, 740_000),
                    "width": width,
                    "height": height,
                },
                ingestion_source=f"blob_trigger:tryon_{stage}",
            )
        else:
            stage = self.rng.choice(["catvton", "qwen"])
            self.add_event(
                event_name="fs.fit.tryon_failed",
                occurred_at=event_at + timedelta(seconds=14),
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                page="detail",
                selected_product_code=product_code,
                payload={
                    "stage": stage,
                    "error_message": self.rng.choice(
                        [
                            "background segmentation mismatch",
                            "pose alignment score below threshold",
                            "upstream tryon endpoint timeout",
                        ]
                    ),
                    "result_file": f"tryon_{session_id}_{stage}.png",
                },
                ingestion_source="http_collect:ui",
            )

    def emit_realtime_sessions(self) -> None:
        minute_cursor = 0
        while minute_cursor < DURATION_MINUTES - 12:
            minute_cursor += self.rng.randint(6, 10)
            if minute_cursor >= DURATION_MINUTES - 6:
                break

            duration_minutes = self.rng.randint(11, 18)
            start_at = START_UTC + timedelta(minutes=minute_cursor, seconds=self.rng.randint(1, 10))
            session_id = self.ids.next_session("realtime")
            request_id = self.ids.next_text("req")
            trace_id = self.ids.next_uuid("trace")
            gender = self.rng.choice(["male", "female"])
            height_cm = round(self.rng.uniform(158, 182), 1)
            weight_kg = round(self.rng.uniform(49, 86), 1)
            decart_enabled = 1 if self.rng.random() < 0.8 else 0

            self.add_event(
                event_name="fs.dx.realtime_session_started",
                occurred_at=start_at,
                request_id=request_id,
                trace_id=trace_id,
                session_id=session_id,
                page="studio",
                payload={
                    "gender": gender,
                    "height_cm": height_cm,
                    "weight_kg": weight_kg,
                    "enable_debug": 0,
                    "request_decart": 1,
                    "decart_enabled": decart_enabled,
                    "decart_mode": "live" if decart_enabled else "disabled",
                    "decart_model": "lucy_2_rt",
                },
                ingestion_source="http_collect:ui",
            )

            for minute_offset in range(duration_minutes):
                minute_index = minute_cursor + minute_offset
                if minute_index >= DURATION_MINUTES:
                    break
                minute_start = START_UTC + timedelta(minutes=minute_index)
                anomaly = 130 <= minute_index <= 134
                frames_this_minute = self.rng.randint(6, 10) if anomaly else self.rng.randint(3, 7)
                for frame_idx in range(frames_this_minute):
                    second_offset = min(58, 4 + frame_idx * 6 + self.rng.randint(0, 2))
                    latency_ms = self.rng.uniform(1450, 2350) if anomaly else self.rng.uniform(210, 760)
                    blur_var = self.rng.uniform(22, 44) if anomaly else self.rng.uniform(72, 128)
                    quality_issue = 1 if anomaly and self.rng.random() < 0.72 else 1 if self.rng.random() < 0.08 else 0
                    payload = {
                        "frame_index": frame_idx + 1 + minute_offset * 10,
                        "view": self.rng.choice(["front", "side", "auto"]),
                        "quality_flag_count": self.rng.randint(1, 3) if quality_issue else 0,
                        "has_quality_issue": quality_issue,
                        "decart_enabled": decart_enabled,
                        "body_shape_top1": self.rng.choice(BODY_SHAPES),
                        "face_shape_top1": self.rng.choice(FACE_SHAPES),
                        "emotion_top1": self.rng.choice(EMOTIONS),
                        "emotion_confidence": round(self.rng.uniform(0.62, 0.96), 3),
                        "latency_ms": round(latency_ms, 3),
                        "face_area_ratio": round(
                            self.rng.uniform(0.055, 0.075) if anomaly else self.rng.uniform(0.082, 0.152),
                            3,
                        ),
                        "blur_var": round(blur_var, 3),
                        "yaw": round(self.rng.uniform(-18, 18) if anomaly else self.rng.uniform(-9, 9), 3),
                        "roll": round(self.rng.uniform(-10, 10) if anomaly else self.rng.uniform(-5, 5), 3),
                        "r1_shoulder_hip": round(self.rng.uniform(0.84, 1.18), 3),
                        "r2_waist_hip": round(self.rng.uniform(0.66, 0.94), 3),
                        "r3_waist_shoulder": round(self.rng.uniform(0.58, 0.9), 3),
                        "r4_abdomen": round(self.rng.uniform(0.72, 1.08), 3),
                        "bmi": round(self.rng.uniform(18.5, 29.5), 3),
                    }
                    self.add_event(
                        event_name="fs.dx.realtime_frame_processed",
                        occurred_at=minute_start + timedelta(seconds=second_offset),
                        request_id=self.ids.next_text("req"),
                        trace_id=trace_id,
                        session_id=session_id,
                        page="studio",
                        payload=payload,
                        ingestion_source="http_collect:ui",
                    )

            stopped_at = START_UTC + timedelta(
                minutes=min(DURATION_MINUTES - 1, minute_cursor + duration_minutes),
                seconds=self.rng.randint(15, 50),
            )
            self.add_event(
                event_name="fs.dx.realtime_session_stopped",
                occurred_at=stopped_at,
                request_id=self.ids.next_text("req"),
                trace_id=trace_id,
                session_id=session_id,
                page="studio",
                payload={
                    "reason": self.rng.choice(["client_stopped", "session_timeout"]),
                    "frame_count": duration_minutes * 5,
                    "session_duration_sec": duration_minutes * 60 + self.rng.randint(0, 59),
                    "decart_enabled": decart_enabled,
                },
                ingestion_source="http_collect:ui",
            )


def build_dataset() -> SampleDataset:
    rng = random.Random(SEED)
    dataset = SampleDataset(rng)

    for minute_index in range(DURATION_MINUTES):
        minute_start = START_UTC + timedelta(minutes=minute_index)
        style_dip = 40 <= minute_index <= 44
        assistant_incident = 75 <= minute_index <= 85

        dataset.emit_shop_activity(minute_start, minute_index)

        chat_count = max(1, int(round(1.6 + rng.uniform(-0.4, 1.0))))
        style_count = 5 if style_dip else max(0, int(round(1.0 + rng.uniform(-0.4, 0.8))))
        orchestrate_count = max(0, int(round(0.9 + rng.uniform(-0.5, 0.7))))

        for idx in range(chat_count):
            dataset.emit_chat_flow(
                minute_start + timedelta(seconds=8 + idx * 9),
                high_latency=assistant_incident and rng.random() < 0.45,
            )

        for idx in range(style_count):
            dataset.emit_style_flow(
                minute_start + timedelta(seconds=14 + idx * 7),
                low_score=style_dip,
            )

        for idx in range(orchestrate_count):
            dataset.emit_orchestrate_flow(
                minute_start + timedelta(seconds=18 + idx * 11),
                incident=assistant_incident,
            )

        if rng.random() < (0.55 if 95 <= minute_index <= 105 else 0.34):
            dataset.emit_tryon_flow(minute_start + timedelta(seconds=36), minute_index=minute_index)

    dataset.emit_realtime_sessions()
    dataset.events.sort(key=lambda item: (item["occurred_at_dt"], item["event_name"], item["event_id"]))
    dataset.blob_assets.sort(key=lambda item: (item["created_at_utc"], item["asset_key"]))
    return dataset


def normalized_event(event: dict[str, Any]) -> dict[str, Any]:
    payload = event["payload"]
    return {
        "occurred_at_dt": event["occurred_at_dt"],
        "window_end_dt": event["occurred_at_dt"].replace(second=0, microsecond=0) + timedelta(minutes=1),
        "event_name": event["event_name"],
        "event_domain": event["event_domain"],
        "request_id": event["request_id"],
        "trace_id": event["trace_id"],
        "session_id": event["session_id"],
        "latency_ms": payload_number(payload, "latency_ms"),
        "tokens_in": payload_number(payload, "tokens_in"),
        "tokens_out": payload_number(payload, "tokens_out"),
        "style_score": payload_number(payload, "style_score"),
        "recommendation_hit_count": payload_number(payload, "recommendation_hit_count"),
        "face_area_ratio": payload_number(payload, "face_area_ratio"),
        "blur_var": payload_number(payload, "blur_var"),
        "yaw": payload_number(payload, "yaw"),
        "roll": payload_number(payload, "roll"),
        "r1_shoulder_hip": payload_number(payload, "r1_shoulder_hip"),
        "r2_waist_hip": payload_number(payload, "r2_waist_hip"),
        "r3_waist_shoulder": payload_number(payload, "r3_waist_shoulder"),
        "r4_abdomen": payload_number(payload, "r4_abdomen"),
        "bmi": payload_number(payload, "bmi"),
        "quality_flag_count": payload_number(payload, "quality_flag_count"),
        "has_quality_issue": int(payload_number(payload, "has_quality_issue") or 0),
        "routed_intent": payload_text(payload, "routed_intent"),
        "flow_intent": payload_text(payload, "intent"),
        "error_flag": 1 if event["event_name"].endswith(".failed") else 0,
        "style_upload_flag": 1 if event["event_name"] == "fs.fit.style_upload_completed" else 0,
        "style_scored_flag": 1 if event["event_name"] == "fs.fit.style_scored" else 0,
        "tryon_completed_flag": 1 if event["event_name"] == "fs.fit.tryon_completed" else 0,
        "recommendation_click_flag": 1 if event["event_name"] == "fs.shop.recommendation_clicked" else 0,
        "hybrid_request_flag": 1 if event["event_name"] == "fs.chat.hybrid_started" else 0,
        "hybrid_success_flag": 1 if event["event_name"] == "fs.chat.hybrid_succeeded" else 0,
        "realtime_session_started_flag": 1 if event["event_name"] == "fs.dx.realtime_session_started" else 0,
        "realtime_frame_flag": 1 if event["event_name"] == "fs.dx.realtime_frame_processed" else 0,
        "realtime_session_stopped_flag": 1 if event["event_name"] == "fs.dx.realtime_session_stopped" else 0,
        "chat_request_flag": 1
        if event["event_name"] == "fs.chat.user_message_sent" and (payload_text(payload, "intent") or "").lower() == "poc"
        else 0,
        "style_request_flag": 1
        if event["event_name"] == "fs.chat.user_message_sent" and (payload_text(payload, "intent") or "").lower() == "style_eval"
        else 0,
        "orchestrate_request_flag": 1 if event["event_name"] == "fs.chat.intent_routed" else 0,
    }


def mean_or_none(values: list[float | int | None]) -> float | None:
    usable = [float(item) for item in values if item is not None]
    if not usable:
        return None
    return sum(usable) / len(usable)


def build_stream_metrics(normalized: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[datetime, str], list[dict[str, Any]]] = defaultdict(list)
    for item in normalized:
        grouped[(item["window_end_dt"], item["event_domain"])].append(item)

    rows: list[dict[str, Any]] = []
    for (window_end_dt, domain), items in sorted(grouped.items()):
        request_count = len(items)
        error_count = sum(entry["error_flag"] for entry in items)
        rows.append(
            {
                "window_end_utc": iso_utc(window_end_dt),
                "event_domain": domain,
                "request_count": request_count,
                "error_count": error_count,
                "error_rate": round(100.0 * error_count / request_count if request_count else 0.0, 3),
                "avg_latency_ms": round_or_none(mean_or_none([entry["latency_ms"] for entry in items])),
                "avg_style_score": round_or_none(mean_or_none([entry["style_score"] for entry in items])),
                "style_upload_count": sum(entry["style_upload_flag"] for entry in items),
                "tryon_completed_count": sum(entry["tryon_completed_flag"] for entry in items),
                "recommendation_click_count": sum(entry["recommendation_click_flag"] for entry in items),
            }
        )
    return rows


def within_window(item: dict[str, Any], *, start_dt: datetime, end_dt: datetime) -> bool:
    return start_dt <= item["occurred_at_dt"] < end_dt


def build_assistant_metrics(normalized: list[dict[str, Any]]) -> list[dict[str, Any]]:
    assistant_source = [
        item
        for item in normalized
        if item["event_name"].startswith("fs.chat.")
        or item["event_name"].startswith("fs.ai.")
        or item["event_name"] in {"fs.fit.style_upload_completed", "fs.fit.style_scored", "fs.shop.recommendation_clicked"}
    ]

    rows: list[dict[str, Any]] = []
    for minute_index in range(DURATION_MINUTES):
        window_end_dt = START_UTC + timedelta(minutes=minute_index + 1)
        for window_minutes in (1, 5):
            if window_minutes == 5 and minute_index < 4:
                continue
            window_start_dt = window_end_dt - timedelta(minutes=window_minutes)
            items = [
                item
                for item in assistant_source
                if within_window(item, start_dt=window_start_dt, end_dt=window_end_dt)
            ]
            assistant_request_count = sum(
                item["chat_request_flag"] + item["style_request_flag"] + item["orchestrate_request_flag"]
                for item in items
            )
            error_count = sum(item["error_flag"] for item in items)
            style_upload_count = sum(item["style_upload_flag"] for item in items)
            style_scored_count = sum(item["style_scored_flag"] for item in items)
            recommendation_success_count = sum(
                1
                for item in items
                if item["event_name"] == "fs.chat.hybrid_succeeded"
                and (item["recommendation_hit_count"] or 0) > 0
            )
            hybrid_request_count = sum(item["hybrid_request_flag"] for item in items)
            hybrid_success_count = sum(item["hybrid_success_flag"] for item in items)
            rows.append(
                {
                    "window_end_utc": iso_utc(window_end_dt),
                    "window_minutes": window_minutes,
                    "assistant_request_count": assistant_request_count,
                    "chat_request_count": sum(item["chat_request_flag"] for item in items),
                    "style_request_count": sum(item["style_request_flag"] for item in items),
                    "orchestrate_request_count": sum(item["orchestrate_request_flag"] for item in items),
                    "routed_chat_count": sum(
                        1
                        for item in items
                        if item["event_name"] == "fs.chat.intent_routed" and (item["routed_intent"] or "").lower() == "chat"
                    ),
                    "routed_style_count": sum(
                        1
                        for item in items
                        if item["event_name"] == "fs.chat.intent_routed" and (item["routed_intent"] or "").lower() == "style"
                    ),
                    "routed_recommend_count": sum(
                        1
                        for item in items
                        if item["event_name"] == "fs.chat.intent_routed" and (item["routed_intent"] or "").lower() == "recommend"
                    ),
                    "routed_hybrid_count": sum(
                        1
                        for item in items
                        if item["event_name"] == "fs.chat.intent_routed" and (item["routed_intent"] or "").lower() == "hybrid"
                    ),
                    "error_count": error_count,
                    "error_rate": round(
                        100.0 * error_count / assistant_request_count if assistant_request_count else 0.0,
                        3,
                    ),
                    "avg_latency_ms": round_or_none(
                        mean_or_none(
                            [
                                item["latency_ms"]
                                for item in items
                                if item["event_name"]
                                in {"fs.ai.generation_succeeded", "fs.chat.hybrid_succeeded", "fs.chat.hybrid_failed"}
                            ]
                        )
                    ),
                    "avg_tokens_in": round_or_none(
                        mean_or_none([item["tokens_in"] for item in items if item["event_name"] == "fs.ai.generation_succeeded"])
                    ),
                    "avg_tokens_out": round_or_none(
                        mean_or_none([item["tokens_out"] for item in items if item["event_name"] == "fs.ai.generation_succeeded"])
                    ),
                    "avg_style_score": round_or_none(mean_or_none([item["style_score"] for item in items])),
                    "avg_recommendation_hit_count": round_or_none(
                        mean_or_none([item["recommendation_hit_count"] for item in items])
                    ),
                    "style_upload_count": style_upload_count,
                    "style_scored_count": style_scored_count,
                    "recommendation_click_count": sum(item["recommendation_click_flag"] for item in items),
                    "recommendation_success_count": recommendation_success_count,
                    "upload_to_style_rate": round(
                        100.0 * style_scored_count / style_upload_count if style_upload_count else 0.0,
                        3,
                    ),
                    "style_to_recommend_rate": round(
                        100.0 * recommendation_success_count / style_scored_count if style_scored_count else 0.0,
                        3,
                    ),
                    "upload_to_recommend_rate": round(
                        100.0 * recommendation_success_count / style_upload_count if style_upload_count else 0.0,
                        3,
                    ),
                    "hybrid_request_count": hybrid_request_count,
                    "hybrid_success_count": hybrid_success_count,
                    "hybrid_success_rate": round(
                        100.0 * hybrid_success_count / hybrid_request_count if hybrid_request_count else 0.0,
                        3,
                    ),
                }
            )
    return rows


def build_realtime_metrics(normalized: list[dict[str, Any]]) -> list[dict[str, Any]]:
    realtime_source = [item for item in normalized if item["event_name"].startswith("fs.dx.realtime_")]
    rows: list[dict[str, Any]] = []

    for minute_index in range(DURATION_MINUTES):
        window_end_dt = START_UTC + timedelta(minutes=minute_index + 1)
        for window_minutes in (1, 5):
            if window_minutes == 5 and minute_index < 4:
                continue
            window_start_dt = window_end_dt - timedelta(minutes=window_minutes)
            items = [
                item
                for item in realtime_source
                if within_window(item, start_dt=window_start_dt, end_dt=window_end_dt)
            ]
            frame_items = [item for item in items if item["event_name"] == "fs.dx.realtime_frame_processed"]
            rows.append(
                {
                    "window_end_utc": iso_utc(window_end_dt),
                    "window_minutes": window_minutes,
                    "session_started_count": sum(item["realtime_session_started_flag"] for item in items),
                    "session_stopped_count": sum(item["realtime_session_stopped_flag"] for item in items),
                    "frame_sample_count": sum(item["realtime_frame_flag"] for item in items),
                    "quality_issue_frame_count": sum(
                        1 for item in frame_items if int(item["has_quality_issue"] or 0) == 1
                    ),
                    "high_latency_frame_count": sum(
                        1 for item in frame_items if (item["latency_ms"] or 0.0) > 1200.0
                    ),
                    "avg_latency_ms": round_or_none(mean_or_none([item["latency_ms"] for item in frame_items])),
                    "avg_face_area_ratio": round_or_none(mean_or_none([item["face_area_ratio"] for item in frame_items])),
                    "avg_blur_var": round_or_none(mean_or_none([item["blur_var"] for item in frame_items])),
                    "avg_yaw": round_or_none(mean_or_none([item["yaw"] for item in frame_items])),
                    "avg_roll": round_or_none(mean_or_none([item["roll"] for item in frame_items])),
                    "avg_r1_shoulder_hip": round_or_none(
                        mean_or_none([item["r1_shoulder_hip"] for item in frame_items])
                    ),
                    "avg_r2_waist_hip": round_or_none(mean_or_none([item["r2_waist_hip"] for item in frame_items])),
                    "avg_r3_waist_shoulder": round_or_none(
                        mean_or_none([item["r3_waist_shoulder"] for item in frame_items])
                    ),
                    "avg_r4_abdomen": round_or_none(mean_or_none([item["r4_abdomen"] for item in frame_items])),
                    "avg_bmi": round_or_none(mean_or_none([item["bmi"] for item in frame_items])),
                }
            )
    return rows


def zscore(current: float | None, history: list[float | None], *, reverse: bool = False) -> float:
    usable = [float(item) for item in history if item is not None]
    if current is None or len(usable) < 5:
        return 0.0
    baseline = statistics.mean(usable)
    deviation = statistics.pstdev(usable)
    if deviation == 0:
        return 0.0
    score = (baseline - current) / deviation if reverse else (current - baseline) / deviation
    return max(0.0, float(score))


def build_realtime_anomalies(realtime_metrics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    one_minute_rows = [row for row in realtime_metrics if int(row["window_minutes"]) == 1]
    rows: list[dict[str, Any]] = []

    for idx, row in enumerate(one_minute_rows):
        history = one_minute_rows[max(0, idx - 20) : idx]
        latency_history = [item["avg_latency_ms"] for item in history]
        blur_history = [item["avg_blur_var"] for item in history]
        latency_score = zscore(row["avg_latency_ms"], latency_history)
        blur_score = zscore(row["avg_blur_var"], blur_history, reverse=True)
        rows.append(
            {
                "window_end_utc": row["window_end_utc"],
                "frame_sample_count": row["frame_sample_count"],
                "avg_latency_ms": row["avg_latency_ms"],
                "avg_blur_var": row["avg_blur_var"],
                "avg_face_area_ratio": row["avg_face_area_ratio"],
                "latency_anomaly_score": round(latency_score, 3),
                "latency_is_anomaly": 1 if (row["avg_latency_ms"] or 0.0) > 1400.0 or latency_score >= 2.6 else 0,
                "blur_anomaly_score": round(blur_score, 3),
                "blur_is_anomaly": 1 if (row["avg_blur_var"] or 999.0) < 50.0 or blur_score >= 2.4 else 0,
            }
        )
    return rows


def build_ops_alerts(
    stream_metrics: list[dict[str, Any]],
    raw_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    alert_rows: list[dict[str, Any]] = []
    state = {"latency_high": False, "error_rate_high": False, "style_score_low": False}

    for minute_index in range(4, DURATION_MINUTES):
        window_end_dt = START_UTC + timedelta(minutes=minute_index + 1)
        cutoff_dt = window_end_dt - timedelta(minutes=5)
        recent_events = [
            event for event in raw_events if cutoff_dt <= event["occurred_at_dt"] < window_end_dt
        ]
        if not recent_events:
            continue

        latency_values = [
            payload_number(event["payload"], "latency_ms")
            for event in recent_events
            if event["event_name"]
            in {
                "fs.ai.generation_succeeded",
                "fs.chat.hybrid_succeeded",
                "fs.chat.hybrid_failed",
                "fs.fit.tryon_completed",
                "fs.fit.tryon_failed",
            }
        ]
        latency_values = [value for value in latency_values if value is not None]
        avg_latency_ms = sum(latency_values) / len(latency_values) if latency_values else None

        assistant_request_count = sum(
            1
            for event in recent_events
            if (
                event["event_name"] == "fs.chat.user_message_sent"
                and (payload_text(event["payload"], "intent") or "").lower() in {"poc", "style_eval"}
            )
            or event["event_name"] == "fs.chat.intent_routed"
        )
        error_count = sum(
            1
            for event in recent_events
            if event["event_name"].endswith("_failed") or event["event_name"].endswith(".failed")
        )
        error_rate = (100.0 * error_count / assistant_request_count) if assistant_request_count else 0.0

        style_scores = [
            payload_number(event["payload"], "style_score")
            for event in recent_events
            if event["event_name"] == "fs.fit.style_scored"
        ]
        style_scores = [value for value in style_scores if value is not None]
        avg_style_score = sum(style_scores) / len(style_scores) if style_scores else None
        style_samples = len(style_scores)

        conditions = {
            "latency_high": avg_latency_ms is not None and avg_latency_ms > 2200.0,
            "error_rate_high": error_rate > 13.0 and avg_latency_ms is not None and avg_latency_ms > 2000.0,
            "style_score_low": style_samples >= 20 and avg_style_score is not None and avg_style_score < 5.0,
        }

        if conditions["latency_high"] and not state["latency_high"]:
            alert_rows.append(
                {
                    "alert_id": uuid5(NAMESPACE_DNS, f"latency_high:{iso_utc(window_end_dt)}").hex,
                    "alert_type": "latency_high",
                    "window_end_utc": iso_utc(window_end_dt),
                    "severity": "high",
                    "message": f"Average latency reached {avg_latency_ms:.1f} ms over the last 5 minutes (threshold 2200.0 ms).",
                    "sent_at_utc": iso_utc(window_end_dt + timedelta(seconds=12)),
                    "status": "sent",
                }
            )

        if conditions["error_rate_high"] and not state["error_rate_high"]:
            alert_rows.append(
                {
                    "alert_id": uuid5(NAMESPACE_DNS, f"error_rate_high:{iso_utc(window_end_dt)}").hex,
                    "alert_type": "error_rate_high",
                    "window_end_utc": iso_utc(window_end_dt),
                    "severity": "high",
                    "message": f"Error rate reached {error_rate:.1f}% over the last 5 minutes (threshold 13.0%).",
                    "sent_at_utc": iso_utc(window_end_dt + timedelta(seconds=15)),
                    "status": "sent",
                }
            )

        if conditions["style_score_low"] and not state["style_score_low"]:
            alert_rows.append(
                {
                    "alert_id": uuid5(NAMESPACE_DNS, f"style_score_low:{iso_utc(window_end_dt)}").hex,
                    "alert_type": "style_score_low",
                    "window_end_utc": iso_utc(window_end_dt),
                    "severity": "medium",
                    "message": f"Average style score dropped to {avg_style_score:.2f} across {style_samples} samples over the last 5 minutes (threshold 5.0).",
                    "sent_at_utc": iso_utc(window_end_dt + timedelta(seconds=18)),
                    "status": "sent",
                }
            )

        state.update(conditions)

    return alert_rows


def build_daily_summary(raw_events: list[dict[str, Any]], ops_alerts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    summary_date = date(2026, 3, 9)
    domain_counts: dict[str, int] = defaultdict(int)
    style_scores: list[float] = []

    for event in raw_events:
        local_date = event["occurred_at_dt"].astimezone(KST).date()
        if local_date != summary_date:
            continue
        domain_counts[event["event_domain"]] += 1
        if event["event_name"] == "fs.fit.style_scored":
            value = payload_number(event["payload"], "style_score")
            if value is not None:
                style_scores.append(float(value))

    summary_json = {
        "summary_date": summary_date.isoformat(),
        "events_total": sum(domain_counts.values()),
        "domain_counts": dict(sorted(domain_counts.items())),
        "avg_style_score": round(sum(style_scores) / len(style_scores), 3) if style_scores else None,
        "alerts_total": len(ops_alerts),
        "generated_at_utc": iso_utc(datetime(2026, 3, 9, 3, 5, tzinfo=UTC)),
    }
    return [
        {
            "summary_date": summary_date.isoformat(),
            "summary_json": json.dumps(summary_json, ensure_ascii=False, sort_keys=True),
            "created_at_utc": iso_utc(datetime(2026, 3, 9, 3, 5, tzinfo=UTC)),
        }
    ]


def build_powerbi_event_rows(raw_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for event in raw_events:
        payload = event["payload"]
        rows.append(
            {
                "event_id": event["event_id"],
                "event_name": event["event_name"],
                "event_domain": event["event_domain"],
                "occurred_at_utc": event["occurred_at_utc"],
                "occurred_at_kst": iso_kst(event["occurred_at_dt"]),
                "received_at_utc": event["received_at_utc"],
                "request_id": event["request_id"],
                "trace_id": event["trace_id"],
                "session_id": event["session_id"],
                "platform": event["platform"],
                "locale": event["locale"],
                "language": event["language"],
                "page": event["page"],
                "selected_product_code": event["selected_product_code"],
                "ingestion_source": event["ingestion_source"],
                "latency_ms": payload_number(payload, "latency_ms"),
                "tokens_in": payload_number(payload, "tokens_in"),
                "tokens_out": payload_number(payload, "tokens_out"),
                "style_score": payload_number(payload, "style_score"),
                "recommendation_hit_count": payload_number(payload, "recommendation_hit_count"),
                "routed_intent": payload_text(payload, "routed_intent"),
                "intent": payload_text(payload, "intent"),
                "frame_index": payload_number(payload, "frame_index"),
                "face_area_ratio": payload_number(payload, "face_area_ratio"),
                "blur_var": payload_number(payload, "blur_var"),
                "yaw": payload_number(payload, "yaw"),
                "roll": payload_number(payload, "roll"),
                "r1_shoulder_hip": payload_number(payload, "r1_shoulder_hip"),
                "r2_waist_hip": payload_number(payload, "r2_waist_hip"),
                "r3_waist_shoulder": payload_number(payload, "r3_waist_shoulder"),
                "r4_abdomen": payload_number(payload, "r4_abdomen"),
                "bmi": payload_number(payload, "bmi"),
                "quality_flag_count": payload_number(payload, "quality_flag_count"),
                "has_quality_issue": payload_number(payload, "has_quality_issue"),
                "stage": payload_text(payload, "stage"),
                "asset_type": payload_text(payload, "asset_type"),
                "error_message": payload_text(payload, "error_message"),
                "payload_json": event["payload_json"],
            }
        )
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: "" if row.get(field) is None else row.get(field) for field in fieldnames})


def write_manifest(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    dataset = build_dataset()
    normalized = [normalized_event(event) for event in dataset.events]
    stream_metrics = build_stream_metrics(normalized)
    assistant_metrics = build_assistant_metrics(normalized)
    realtime_metrics = build_realtime_metrics(normalized)
    realtime_anomalies = build_realtime_anomalies(realtime_metrics)
    ops_alerts = build_ops_alerts(stream_metrics, dataset.events)
    daily_summary = build_daily_summary(dataset.events, ops_alerts)
    powerbi_events = build_powerbi_event_rows(dataset.events)

    raw_event_rows = [
        {
            key: event[key]
            for key in [
                "event_id",
                "event_name",
                "event_domain",
                "occurred_at_utc",
                "received_at_utc",
                "request_id",
                "trace_id",
                "session_id",
                "user_id",
                "anonymous_id",
                "platform",
                "locale",
                "language",
                "page",
                "selected_product_code",
                "payload_json",
                "ingestion_source",
                "created_at_utc",
            ]
        }
        for event in dataset.events
    ]

    write_csv(
        OUTPUT_DIR / "raw_events.csv",
        raw_event_rows,
        [
            "event_id",
            "event_name",
            "event_domain",
            "occurred_at_utc",
            "received_at_utc",
            "request_id",
            "trace_id",
            "session_id",
            "user_id",
            "anonymous_id",
            "platform",
            "locale",
            "language",
            "page",
            "selected_product_code",
            "payload_json",
            "ingestion_source",
            "created_at_utc",
        ],
    )
    write_csv(
        OUTPUT_DIR / "raw_events_powerbi.csv",
        powerbi_events,
        [
            "event_id",
            "event_name",
            "event_domain",
            "occurred_at_utc",
            "occurred_at_kst",
            "received_at_utc",
            "request_id",
            "trace_id",
            "session_id",
            "platform",
            "locale",
            "language",
            "page",
            "selected_product_code",
            "ingestion_source",
            "latency_ms",
            "tokens_in",
            "tokens_out",
            "style_score",
            "recommendation_hit_count",
            "routed_intent",
            "intent",
            "frame_index",
            "face_area_ratio",
            "blur_var",
            "yaw",
            "roll",
            "r1_shoulder_hip",
            "r2_waist_hip",
            "r3_waist_shoulder",
            "r4_abdomen",
            "bmi",
            "quality_flag_count",
            "has_quality_issue",
            "stage",
            "asset_type",
            "error_message",
            "payload_json",
        ],
    )
    write_csv(
        OUTPUT_DIR / "blob_assets.csv",
        dataset.blob_assets,
        [
            "asset_key",
            "asset_type",
            "container_name",
            "blob_name",
            "content_type",
            "byte_size",
            "width",
            "height",
            "created_at_utc",
            "request_id",
            "trace_id",
            "session_id",
            "metadata_json",
        ],
    )
    write_csv(
        OUTPUT_DIR / "stream_metrics_1m.csv",
        stream_metrics,
        [
            "window_end_utc",
            "event_domain",
            "request_count",
            "error_count",
            "error_rate",
            "avg_latency_ms",
            "avg_style_score",
            "style_upload_count",
            "tryon_completed_count",
            "recommendation_click_count",
        ],
    )
    write_csv(
        OUTPUT_DIR / "assistant_metrics_windowed.csv",
        assistant_metrics,
        [
            "window_end_utc",
            "window_minutes",
            "assistant_request_count",
            "chat_request_count",
            "style_request_count",
            "orchestrate_request_count",
            "routed_chat_count",
            "routed_style_count",
            "routed_recommend_count",
            "routed_hybrid_count",
            "error_count",
            "error_rate",
            "avg_latency_ms",
            "avg_tokens_in",
            "avg_tokens_out",
            "avg_style_score",
            "avg_recommendation_hit_count",
            "style_upload_count",
            "style_scored_count",
            "recommendation_click_count",
            "recommendation_success_count",
            "upload_to_style_rate",
            "style_to_recommend_rate",
            "upload_to_recommend_rate",
            "hybrid_request_count",
            "hybrid_success_count",
            "hybrid_success_rate",
        ],
    )
    write_csv(
        OUTPUT_DIR / "realtime_metrics_windowed.csv",
        realtime_metrics,
        [
            "window_end_utc",
            "window_minutes",
            "session_started_count",
            "session_stopped_count",
            "frame_sample_count",
            "quality_issue_frame_count",
            "high_latency_frame_count",
            "avg_latency_ms",
            "avg_face_area_ratio",
            "avg_blur_var",
            "avg_yaw",
            "avg_roll",
            "avg_r1_shoulder_hip",
            "avg_r2_waist_hip",
            "avg_r3_waist_shoulder",
            "avg_r4_abdomen",
            "avg_bmi",
        ],
    )
    write_csv(
        OUTPUT_DIR / "realtime_anomaly_windowed.csv",
        realtime_anomalies,
        [
            "window_end_utc",
            "frame_sample_count",
            "avg_latency_ms",
            "avg_blur_var",
            "avg_face_area_ratio",
            "latency_anomaly_score",
            "latency_is_anomaly",
            "blur_anomaly_score",
            "blur_is_anomaly",
        ],
    )
    write_csv(
        OUTPUT_DIR / "ops_alert_log.csv",
        ops_alerts,
        ["alert_id", "alert_type", "window_end_utc", "severity", "message", "sent_at_utc", "status"],
    )
    write_csv(
        OUTPUT_DIR / "daily_ops_summary.csv",
        daily_summary,
        ["summary_date", "summary_json", "created_at_utc"],
    )

    manifest = {
        "seed": SEED,
        "time_range_utc": {
            "start": iso_utc(START_UTC),
            "end": iso_utc(START_UTC + timedelta(minutes=DURATION_MINUTES) - timedelta(seconds=1)),
        },
        "time_range_kst": {
            "start": iso_kst(START_UTC),
            "end": iso_kst(START_UTC + timedelta(minutes=DURATION_MINUTES) - timedelta(seconds=1)),
        },
        "files": {
            "raw_events.csv": len(raw_event_rows),
            "raw_events_powerbi.csv": len(powerbi_events),
            "blob_assets.csv": len(dataset.blob_assets),
            "stream_metrics_1m.csv": len(stream_metrics),
            "assistant_metrics_windowed.csv": len(assistant_metrics),
            "realtime_metrics_windowed.csv": len(realtime_metrics),
            "realtime_anomaly_windowed.csv": len(realtime_anomalies),
            "ops_alert_log.csv": len(ops_alerts),
            "daily_ops_summary.csv": len(daily_summary),
        },
        "notes": [
            "style score dip between 2026-03-09 00:40Z and 00:44Z",
            "assistant latency and hybrid failures between 2026-03-09 01:15Z and 01:25Z",
            "realtime frame anomaly spike between 2026-03-09 02:10Z and 02:14Z",
        ],
    }
    write_manifest(OUTPUT_DIR / "manifest.json", manifest)

    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
