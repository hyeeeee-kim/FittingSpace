from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from openai import AzureOpenAI

from app.core.config import Settings
from app.schemas.recommend import (
    RecommendCoordinateSet,
    RecommendFilters,
    RecommendImageItem,
    RecommendOutfitDebug,
    RecommendProductResult,
    RecommendRequest,
    RecommendScoreBreakdown,
)
from app.services.blob_sas import BlobSASError, BlobSASService
from app.services.coordinate_engine import CoordinateCandidateItem, CoordinateEngine
from app.services.scoring_rules import (
    OUTFIT_CANDIDATE_POOL_MAX,
    OUTFIT_CANDIDATE_POOL_MIN,
    OUTFIT_CANDIDATE_POOL_MULTIPLIER,
    OUTFIT_OVERALL_POOL_MAX,
    OUTFIT_OVERALL_POOL_MIN,
    OUTFIT_OVERALL_POOL_MULTIPLIER,
)

VALID_MODES = {"single", "overall", "outfit"}
VALID_CATEGORIES = {"upper", "bottom", "overall"}
VALID_GENDERS = {"male", "female", "unisex"}
VALID_SEASONS = {"\ubd04", "\uc5ec\ub984", "\uac00\uc744", "\uaca8\uc6b8", "\uc0ac\uacc4\uc808"}
VALID_OCCASIONS = {"office", "daily", "date", "formal", "festival", "vacation"}


@dataclass(frozen=True, slots=True)
class RankedResult:
    index: int
    score: float


class RecommendationServiceError(Exception):
    pass


class RecommendationService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._project_root = Path(__file__).resolve().parents[2]
        self._metadata_path = self._project_root / "metadata" / "metadata.json"
        self._embeddings_path = self._project_root / "data" / "embeddings.npy"
        self._embeddings_meta_path = self._project_root / "data" / "embeddings_meta.json"

        self._metadata: list[dict[str, Any]] | None = None
        self._embeddings: np.ndarray | None = None
        self._embeddings_meta: dict[str, Any] | None = None
        self._azure_client: AzureOpenAI | None = None
        self._sas_service: BlobSASService | None = None

    def ensure_runtime_config(self) -> None:
        self._require_env("AZURE_OPENAI_ENDPOINT")
        self._require_env("AZURE_OPENAI_API_KEY")
        self._require_env("AZURE_OPENAI_API_VERSION")
        self._require_env("AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT")
        self._require_env("AZURE_STORAGE_ACCOUNT_KEY")

    def validate_request_or_raise(self, body: RecommendRequest) -> None:
        query = body.query.strip()
        if not query:
            raise ValueError("query must not be empty")
        if body.top_k <= 0:
            raise ValueError("top_k must be greater than 0")
        if body.mode not in VALID_MODES:
            raise ValueError("invalid mode; allowed: single, overall, outfit")

        filters = body.filters or RecommendFilters()
        if filters.category and filters.category not in VALID_CATEGORIES:
            raise ValueError("invalid filters.category")
        if filters.gender and filters.gender not in VALID_GENDERS:
            raise ValueError("invalid filters.gender")
        if filters.season and filters.season not in VALID_SEASONS:
            raise ValueError("invalid filters.season")
        if filters.occasion and filters.occasion not in VALID_OCCASIONS:
            raise ValueError("invalid filters.occasion")

    @staticmethod
    def _candidate_pool_size(top_k: int) -> int:
        return max(OUTFIT_CANDIDATE_POOL_MIN, min(OUTFIT_CANDIDATE_POOL_MAX, top_k * OUTFIT_CANDIDATE_POOL_MULTIPLIER))

    @staticmethod
    def _overall_pool_size(top_k: int) -> int:
        return max(OUTFIT_OVERALL_POOL_MIN, min(OUTFIT_OVERALL_POOL_MAX, top_k * OUTFIT_OVERALL_POOL_MULTIPLIER))

    def load_assets(self) -> None:
        if self._metadata is not None and self._embeddings is not None and self._embeddings_meta is not None:
            return

        if not self._metadata_path.exists():
            raise RecommendationServiceError(f"metadata file not found: {self._metadata_path}")
        if not self._embeddings_path.exists():
            raise RecommendationServiceError(f"embeddings file not found: {self._embeddings_path}")
        if not self._embeddings_meta_path.exists():
            raise RecommendationServiceError(
                f"embeddings metadata file not found: {self._embeddings_meta_path}"
            )

        with self._metadata_path.open("r", encoding="utf-8") as f:
            metadata = json.load(f)
        if not isinstance(metadata, list):
            raise RecommendationServiceError("metadata.json must contain a top-level array")

        embeddings = np.load(self._embeddings_path)
        if embeddings.ndim != 2:
            raise RecommendationServiceError(
                f"embeddings must be a 2D matrix, got shape={embeddings.shape}"
            )

        with self._embeddings_meta_path.open("r", encoding="utf-8") as f:
            embeddings_meta = json.load(f)
        if not isinstance(embeddings_meta, dict):
            raise RecommendationServiceError("embeddings_meta.json must contain a top-level object")

        self._validate_alignment(metadata, embeddings, embeddings_meta)

        self._metadata = metadata
        self._embeddings = embeddings
        self._embeddings_meta = embeddings_meta

    def _validate_alignment(
        self,
        metadata: list[dict[str, Any]],
        embeddings: np.ndarray,
        embeddings_meta: dict[str, Any],
    ) -> None:
        metadata_count = len(metadata)
        embedding_rows = int(embeddings.shape[0])
        meta_count = int(embeddings_meta.get("count", -1))
        meta_product_ids = embeddings_meta.get("product_ids")
        if not isinstance(meta_product_ids, list):
            raise RecommendationServiceError("embeddings_meta.json missing list field: product_ids")

        if embedding_rows != metadata_count:
            raise RecommendationServiceError(
                f"alignment mismatch: embedding rows={embedding_rows}, metadata count={metadata_count}"
            )
        if meta_count != metadata_count:
            raise RecommendationServiceError(
                f"alignment mismatch: embeddings_meta count={meta_count}, metadata count={metadata_count}"
            )
        if len(meta_product_ids) != metadata_count:
            raise RecommendationServiceError(
                "alignment mismatch: embeddings_meta product_ids length="
                f"{len(meta_product_ids)}, metadata count={metadata_count}"
            )

        metadata_ids: list[str] = []
        for idx, product in enumerate(metadata):
            if not isinstance(product, dict):
                raise RecommendationServiceError(f"metadata[{idx}] must be an object")
            product_id = product.get("product_id")
            if not isinstance(product_id, str) or not product_id:
                raise RecommendationServiceError(f"metadata[{idx}] missing valid product_id")
            metadata_ids.append(product_id)

        if meta_product_ids != metadata_ids:
            for idx, (left, right) in enumerate(zip(meta_product_ids, metadata_ids)):
                if left != right:
                    raise RecommendationServiceError(
                        f"product_id order mismatch at index {idx}: "
                        f"embeddings_meta='{left}' metadata='{right}'"
                    )
            raise RecommendationServiceError("product_id alignment mismatch")

    def _require_env(self, name: str) -> str:
        settings_value_map = {
            "AZURE_OPENAI_ENDPOINT": self._settings.azure_openai_endpoint,
            "AZURE_OPENAI_API_KEY": self._settings.azure_openai_api_key,
            "AZURE_OPENAI_API_VERSION": self._settings.azure_openai_api_version,
            "AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT": self._settings.azure_openai_embeddings_deployment,
            "AZURE_STORAGE_ACCOUNT_KEY": self._settings.azure_storage_account_key,
        }
        raw_value = settings_value_map.get(name)
        value = str(raw_value).strip() if raw_value is not None else os.getenv(name, "").strip()
        if not value:
            raise RecommendationServiceError(f"missing required environment variable: {name}")
        return value

    def _get_azure_client(self) -> AzureOpenAI:
        if self._azure_client is None:
            endpoint = self._require_env("AZURE_OPENAI_ENDPOINT")
            api_key = self._require_env("AZURE_OPENAI_API_KEY")
            api_version = self._require_env("AZURE_OPENAI_API_VERSION")
            self._azure_client = AzureOpenAI(
                azure_endpoint=endpoint,
                api_key=api_key,
                api_version=api_version,
            )
        return self._azure_client

    def _get_embeddings_deployment(self) -> str:
        return self._require_env("AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT")

    def _get_sas_service(self) -> BlobSASService:
        if self._sas_service is None:
            account_key = self._require_env("AZURE_STORAGE_ACCOUNT_KEY")
            self._sas_service = BlobSASService(
                account_name="3dt1stteam3",
                account_key=account_key,
                expiry_minutes=30,
            )
        return self._sas_service

    def embed_query(self, query: str) -> np.ndarray:
        client = self._get_azure_client()
        deployment = self._get_embeddings_deployment()
        response = client.embeddings.create(model=deployment, input=query)
        if not response.data:
            raise RecommendationServiceError("query embedding response is empty")

        vector = response.data[0].embedding
        if not vector:
            raise RecommendationServiceError("query embedding vector is empty")
        return np.asarray(vector, dtype=np.float32)

    def apply_filters(
        self,
        *,
        category: str | None,
        gender: str | None,
        season: str | None,
        occasion: str | None,
    ) -> list[int]:
        if self._metadata is None:
            raise RecommendationServiceError("metadata is not loaded")

        indices: list[int] = []
        for idx, product in enumerate(self._metadata):
            if category and product.get("category_code") != category:
                continue
            if gender and product.get("gender") != gender:
                continue
            if season and season not in (product.get("season") or []):
                continue
            if occasion and occasion not in (product.get("occasion") or []):
                continue
            indices.append(idx)
        return indices

    def cosine_similarity_search(
        self,
        query_vector: np.ndarray,
        candidate_indices: list[int],
        top_k: int,
    ) -> list[RankedResult]:
        if self._embeddings is None:
            raise RecommendationServiceError("embeddings are not loaded")
        if not candidate_indices:
            return []

        embeddings = self._embeddings
        if embeddings.shape[1] != query_vector.shape[0]:
            raise RecommendationServiceError(
                "embedding dimension mismatch: "
                f"products={embeddings.shape[1]} query={query_vector.shape[0]}"
            )

        candidate_matrix = embeddings[candidate_indices]
        query_norm = float(np.linalg.norm(query_vector))
        candidate_norms = np.linalg.norm(candidate_matrix, axis=1)
        dots = candidate_matrix @ query_vector
        denom = candidate_norms * query_norm
        scores = np.divide(
            dots,
            denom,
            out=np.zeros_like(dots, dtype=np.float32),
            where=denom > 0,
        )

        k = min(top_k, len(candidate_indices))
        top_local_indices = np.argsort(-scores)[:k]
        return [
            RankedResult(index=candidate_indices[int(local_idx)], score=float(scores[int(local_idx)]))
            for local_idx in top_local_indices
        ]

    def _candidate_items_from_ranked(self, ranked: list[RankedResult]) -> list[CoordinateCandidateItem]:
        if self._metadata is None:
            raise RecommendationServiceError("metadata is not loaded")

        sas_service = self._get_sas_service()
        candidates: list[CoordinateCandidateItem] = []

        for rank, item in enumerate(ranked, start=1):
            product = self._metadata[item.index]
            raw_images = product.get("images") or []
            images: list[RecommendImageItem] = []
            thumbnail_url: str | None = None

            if isinstance(raw_images, list):
                for image in raw_images:
                    if not isinstance(image, dict):
                        continue
                    container = str(image.get("container", "")).strip()
                    blob = str(image.get("blob", "")).strip()
                    role = str(image.get("role", "")).strip() or "unknown"
                    if not container or not blob:
                        continue
                    try:
                        sas_url = sas_service.generate_blob_read_url(container=container, blob=blob)
                    except BlobSASError as exc:
                        raise RecommendationServiceError(f"SAS generation failed: {exc}") from exc
                    image_item = RecommendImageItem(
                        container=container,
                        blob=blob,
                        role=role,
                        sas_url=sas_url,
                    )
                    images.append(image_item)

            for image in images:
                if image.role == "product":
                    thumbnail_url = image.sas_url
                    break
            if thumbnail_url is None and images:
                thumbnail_url = images[0].sas_url

            product_result = RecommendProductResult(
                rank=rank,
                product_id=str(product.get("product_id", "")),
                name=str(product.get("name", "")),
                category_code=str(product.get("category_code", "")),
                category_label=str(product.get("category_label", "")),
                score=round(item.score, 4),
                style_tags=list(product.get("style_tags", []) or []),
                occasion=list(product.get("occasion", []) or []),
                thumbnail_url=thumbnail_url,
                images=images,
            )
            candidates.append(
                CoordinateCandidateItem(
                    product=product_result,
                    metadata=product,
                    retrieval_score=float(item.score),
                )
            )

        return candidates

    def _result_from_ranked(self, ranked: list[RankedResult]) -> list[RecommendProductResult]:
        candidates = self._candidate_items_from_ranked(ranked)
        return [candidate.product for candidate in candidates]

    def recommend_single_or_overall(self, body: RecommendRequest) -> dict[str, Any]:
        self.ensure_runtime_config()
        self.load_assets()

        filters = body.filters or RecommendFilters()
        forced_category = "overall" if body.mode == "overall" else filters.category
        candidate_indices = self.apply_filters(
            category=forced_category,
            gender=filters.gender,
            season=filters.season,
            occasion=filters.occasion,
        )
        if not candidate_indices:
            return {"results": []}

        query_vector = self.embed_query(body.query.strip())
        ranked = self.cosine_similarity_search(
            query_vector=query_vector,
            candidate_indices=candidate_indices,
            top_k=body.top_k,
        )
        return {"results": self._result_from_ranked(ranked)}

    def recommend_outfit(self, body: RecommendRequest) -> dict[str, Any]:
        self.ensure_runtime_config()
        self.load_assets()

        filters = body.filters or RecommendFilters()
        query_vector = self.embed_query(body.query.strip())
        candidate_pool = self._candidate_pool_size(body.top_k)
        overall_pool = self._overall_pool_size(body.top_k)

        upper_indices = self.apply_filters(
            category="upper",
            gender=filters.gender,
            season=filters.season,
            occasion=filters.occasion,
        )
        bottom_indices = self.apply_filters(
            category="bottom",
            gender=filters.gender,
            season=filters.season,
            occasion=filters.occasion,
        )
        overall_indices = self.apply_filters(
            category="overall",
            gender=filters.gender,
            season=filters.season,
            occasion=filters.occasion,
        )

        upper_ranked = self.cosine_similarity_search(
            query_vector=query_vector,
            candidate_indices=upper_indices,
            top_k=candidate_pool,
        )
        bottom_ranked = self.cosine_similarity_search(
            query_vector=query_vector,
            candidate_indices=bottom_indices,
            top_k=candidate_pool,
        )
        overall_ranked = self.cosine_similarity_search(
            query_vector=query_vector,
            candidate_indices=overall_indices,
            top_k=overall_pool,
        )

        upper_candidates = self._candidate_items_from_ranked(upper_ranked)
        bottom_candidates = self._candidate_items_from_ranked(bottom_ranked)
        overall_candidates = self._candidate_items_from_ranked(overall_ranked)

        engine = CoordinateEngine(
            query=body.query.strip(),
            top_k=body.top_k,
            requested_occasion=filters.occasion,
            requested_season=filters.season,
        )
        coordinate_sets_payload, debug_payload = engine.build_coordinate_sets(
            upper_candidates=upper_candidates,
            bottom_candidates=bottom_candidates,
            overall_candidates=overall_candidates,
        )

        coordinate_sets: list[RecommendCoordinateSet] = []
        for payload in coordinate_sets_payload:
            breakdown = RecommendScoreBreakdown.model_validate(payload["score_breakdown"])
            coordinate_sets.append(
                RecommendCoordinateSet(
                    rank=payload["rank"],
                    score=payload["score"],
                    score_breakdown=breakdown,
                    type=payload["type"],
                    upper=payload.get("upper"),
                    bottom=payload.get("bottom"),
                    overall=payload.get("overall"),
                    reason_tags=payload.get("reason_tags", []),
                )
            )

        debug = RecommendOutfitDebug.model_validate(debug_payload)
        # Keep previous fields for backward compatibility with existing clients.
        legacy_upper = [candidate.product for candidate in upper_candidates[:3]]
        legacy_bottom = [candidate.product for candidate in bottom_candidates[:3]]

        return {
            "coordinate_sets": coordinate_sets,
            "debug": debug,
            "upper_results": legacy_upper,
            "bottom_results": legacy_bottom,
        }
