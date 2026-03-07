from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class OrchestrateImages(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_outfit: HttpUrl | None = None
    product: HttpUrl | None = None
    tryon: HttpUrl | None = None

    def has_any_image(self) -> bool:
        return bool(self.user_outfit or self.product or self.tryon)

    def image_roles(self) -> list[str]:
        roles: list[str] = []
        if self.user_outfit:
            roles.append("user_outfit")
        if self.product:
            roles.append("product")
        if self.tryon:
            roles.append("tryon")
        return roles

    def image_urls_for_style(self) -> dict[str, str]:
        urls: dict[str, str] = {}
        if self.user_outfit:
            urls["user_outfit"] = str(self.user_outfit)
        if self.product:
            urls["product"] = str(self.product)
        if self.tryon:
            urls["tryon"] = str(self.tryon)
        return urls


class OrchestrateContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gender: str | None = None
    season: str | None = None
    occasion: str | None = None
    category: str | None = None

    def clean_dict(self) -> dict[str, str]:
        return {
            key: value.strip()
            for key, value in self.model_dump().items()
            if isinstance(value, str) and value.strip()
        }


class OrchestrateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=5000)
    images: OrchestrateImages | None = None
    context: OrchestrateContext = Field(default_factory=OrchestrateContext)
    top_k: int = 5
    mode: str | None = None


class OrchestrateSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    one_line: str
    next_action: str


class OrchestrateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trace_id: str
    request_id: str
    intent: Literal["chat", "style", "recommend", "hybrid"]
    latency_ms: int
    data: dict[str, Any]
