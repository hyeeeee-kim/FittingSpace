from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class StyleImages(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_outfit: HttpUrl
    product: HttpUrl | None = None
    tryon: HttpUrl | None = None

    def image_types_present(self) -> list[str]:
        present: list[str] = ["user_outfit"]
        if self.product:
            present.append("product")
        if self.tryon:
            present.append("tryon")
        return present

    def image_urls_for_model(self) -> dict[str, str]:
        urls: dict[str, str] = {"user_outfit": str(self.user_outfit)}
        if self.product:
            urls["product"] = str(self.product)
        if self.tryon:
            urls["tryon"] = str(self.tryon)
        return urls


class StyleContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occasion: str | None = None
    season: str | None = None
    gender: str | None = None
    category: str | None = None

    def clean_dict(self) -> dict[str, str]:
        return {k: v for k, v in self.model_dump().items() if isinstance(v, str) and v.strip()}


class StyleChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trace_id: UUID | None = None
    session_id: UUID | None = None
    message: str = Field(min_length=1, max_length=5000)
    images: StyleImages
    context: StyleContext = Field(default_factory=StyleContext)


class TpoLabelReason(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Literal["daily", "date", "festival", "formal", "office", "vacation"]
    reason: str = Field(min_length=1, max_length=240)


class StyleTpoGroups(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary: list[TpoLabelReason] = Field(min_length=1, max_length=3)
    secondary: list[TpoLabelReason] = Field(default_factory=list, max_length=3)
    avoid: list[TpoLabelReason] = Field(default_factory=list, max_length=3)


class StyleMinimalChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["replace_upper", "replace_bottom", "replace_with_overall"]
    reason: str = Field(min_length=1, max_length=300)
    expected_effect: str = Field(min_length=1, max_length=120)
    product_id: str | None = Field(default=None, min_length=1, max_length=120)


class StyleEvaluationPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    style_score: float = Field(ge=0.0, le=10.0)
    one_line: str = Field(min_length=1, max_length=300)
    strengths: list[str] = Field(min_length=1, max_length=5)
    cautions: list[str] = Field(default_factory=list, max_length=5)
    tpo: StyleTpoGroups
    minimal_change: StyleMinimalChange
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class StyleChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trace_id: str
    request_id: str
    session_id: str
    style_score: float
    one_line: str
    strengths: list[str]
    cautions: list[str]
    tpo: StyleTpoGroups
    minimal_change: StyleMinimalChange
    latency_ms: int
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


def style_payload_reply_length(payload: StyleEvaluationPayload) -> int:
    serialized = payload.model_dump_json(
        include={"style_score", "one_line", "strengths", "cautions", "tpo", "minimal_change"}
    )
    return len(serialized)


def style_payload_response_dict(payload: StyleEvaluationPayload) -> dict[str, Any]:
    return payload.model_dump(
        include={"style_score", "one_line", "strengths", "cautions", "tpo", "minimal_change", "confidence"}
    )
