from __future__ import annotations

import json
import os
import random
import time
from pathlib import Path
from typing import Any

import numpy as np
from dotenv import load_dotenv
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AzureOpenAI,
    InternalServerError,
    RateLimitError,
)

MODEL_NAME = "text-embedding-3-large"
BATCH_SIZE = 16
MAX_RETRIES = 5
BASE_BACKOFF_SECONDS = 1.0

REQUIRED_FIELDS = [
    "product_id",
    "category_code",
    "name",
    "gender",
    "season",
    "occasion",
    "style_tags",
    "style_keywords",
    "color",
    "fit",
    "material",
    "match",
    "desc",
]


def _normalize_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return " ".join(value.replace(",", " ").split())
    return " ".join(str(value).replace(",", " ").split())


def _normalize_list(value: Any) -> list[str]:
    if isinstance(value, list):
        items = value
    else:
        items = [value]

    normalized: list[str] = []
    for item in items:
        text = _normalize_text(item)
        if text:
            normalized.append(text)
    return normalized


def assemble_embedding_text(product: dict) -> str:
    first_line = " ".join(
        part
        for part in [
            _normalize_text(product.get("category_code")),
            _normalize_text(product.get("name")),
            _normalize_text(product.get("gender")),
        ]
        if part
    )

    season_line = " ".join(_normalize_list(product.get("season")))
    occasion_line = " ".join(_normalize_list(product.get("occasion")))
    style_tags_line = " ".join(_normalize_list(product.get("style_tags")))
    style_keywords_lines = _normalize_list(product.get("style_keywords"))

    color_fit_material_line = " ".join(
        part
        for part in [
            " ".join(_normalize_list(product.get("color"))),
            _normalize_text(product.get("fit")),
            " ".join(_normalize_list(product.get("material"))),
        ]
        if part
    )

    match_line = " ".join(_normalize_list(product.get("match")))
    desc_line = _normalize_text(product.get("desc"))

    lines: list[str] = [first_line, season_line, occasion_line, style_tags_line]
    lines.extend(style_keywords_lines)
    lines.extend([color_fit_material_line, match_line, desc_line])

    return "\n".join(line for line in lines if line)


def _validate_required_fields(product: dict, index: int) -> None:
    missing: list[str] = []
    for field in REQUIRED_FIELDS:
        if field not in product:
            missing.append(field)
            continue

        value = product[field]
        if value is None:
            missing.append(field)
        elif isinstance(value, str) and not value.strip():
            missing.append(field)
        elif isinstance(value, list) and len(value) == 0:
            missing.append(field)

    if missing:
        product_id = product.get("product_id", f"index_{index}")
        missing_csv = ", ".join(missing)
        raise ValueError(
            f"Product '{product_id}' is missing required fields: {missing_csv}"
        )


def _load_metadata(metadata_path: Path) -> list[dict]:
    with metadata_path.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    if not isinstance(payload, list):
        raise ValueError("metadata.json must contain a top-level array")

    products: list[dict] = []
    for idx, item in enumerate(payload):
        if not isinstance(item, dict):
            raise ValueError(f"metadata[{idx}] must be an object")
        _validate_required_fields(item, idx)
        products.append(item)
    return products


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise EnvironmentError(f"Missing required environment variable: {name}")
    return value


def _is_transient_error(exc: Exception) -> bool:
    if isinstance(
        exc,
        (APIConnectionError, APITimeoutError, RateLimitError, InternalServerError),
    ):
        return True

    if isinstance(exc, APIStatusError):
        return exc.status_code in {408, 409, 429, 500, 502, 503, 504}

    return False


def _embed_batch(client: AzureOpenAI, deployment: str, texts: list[str]) -> list[list[float]]:
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = client.embeddings.create(model=deployment, input=texts)
            data = getattr(response, "data", None)
            if not data:
                raise RuntimeError("Embedding API returned empty data")

            ordered = sorted(data, key=lambda item: getattr(item, "index", 0))
            vectors = [item.embedding for item in ordered]
            if len(vectors) != len(texts):
                raise RuntimeError(
                    f"Embedding count mismatch: requested={len(texts)} got={len(vectors)}"
                )
            return vectors
        except Exception as exc:
            if attempt >= MAX_RETRIES or not _is_transient_error(exc):
                raise
            backoff = BASE_BACKOFF_SECONDS * (2 ** (attempt - 1)) + random.uniform(0, 0.5)
            time.sleep(backoff)

    raise RuntimeError("Failed to generate embeddings after retries")


def main() -> None:
    started_at = time.perf_counter()

    project_root = Path(__file__).resolve().parents[1]
    metadata_path = project_root / "metadata" / "metadata.json"
    data_dir = project_root / "data"
    embeddings_path = data_dir / "embeddings.npy"
    embeddings_meta_path = data_dir / "embeddings_meta.json"

    load_dotenv(project_root / ".env")

    endpoint = _require_env("AZURE_OPENAI_ENDPOINT")
    api_key = _require_env("AZURE_OPENAI_API_KEY")
    api_version = _require_env("AZURE_OPENAI_API_VERSION")
    embeddings_deployment = _require_env("AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT")

    products = _load_metadata(metadata_path)
    texts = [assemble_embedding_text(product) for product in products]

    client = AzureOpenAI(
        azure_endpoint=endpoint,
        api_key=api_key,
        api_version=api_version,
    )

    all_vectors: list[list[float]] = []
    for start in range(0, len(texts), BATCH_SIZE):
        batch_texts = texts[start : start + BATCH_SIZE]
        batch_vectors = _embed_batch(client, embeddings_deployment, batch_texts)
        all_vectors.extend(batch_vectors)

    if not all_vectors:
        raise RuntimeError("No embeddings were generated")

    dimensions = {len(vector) for vector in all_vectors}
    if len(dimensions) != 1:
        raise RuntimeError(f"Inconsistent embedding dimensions detected: {dimensions}")
    dimension = dimensions.pop()

    embedding_matrix = np.asarray(all_vectors, dtype=np.float32)
    data_dir.mkdir(parents=True, exist_ok=True)
    np.save(embeddings_path, embedding_matrix)

    meta = {
        "model": MODEL_NAME,
        "dimension": dimension,
        "count": len(products),
        "product_ids": [product["product_id"] for product in products],
    }
    with embeddings_meta_path.open("w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    elapsed = time.perf_counter() - started_at
    print(f"Number of products processed: {len(products)}")
    print(f"Embedding dimension: {dimension}")
    print(f"Elapsed time: {elapsed:.2f}s")


if __name__ == "__main__":
    main()
