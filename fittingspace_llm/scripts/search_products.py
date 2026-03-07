from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
from dotenv import load_dotenv
from openai import AzureOpenAI


def load_metadata(metadata_path: Path) -> list[dict[str, Any]]:
    if not metadata_path.exists():
        raise FileNotFoundError(f"Metadata file not found: {metadata_path}")

    with metadata_path.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    if not isinstance(payload, list):
        raise ValueError("metadata.json must contain a top-level array")

    for idx, item in enumerate(payload):
        if not isinstance(item, dict):
            raise ValueError(f"metadata[{idx}] must be an object")
        if "product_id" not in item:
            raise ValueError(f"metadata[{idx}] missing required field: product_id")

    return payload


def load_embeddings(
    embeddings_path: Path,
    embeddings_meta_path: Path,
) -> tuple[np.ndarray, dict[str, Any]]:
    if not embeddings_path.exists():
        raise FileNotFoundError(f"Embeddings file not found: {embeddings_path}")
    if not embeddings_meta_path.exists():
        raise FileNotFoundError(f"Embeddings metadata file not found: {embeddings_meta_path}")

    matrix = np.load(embeddings_path)
    if matrix.ndim != 2:
        raise ValueError(
            f"Embeddings array must be 2D, got shape {matrix.shape} from {embeddings_path}"
        )

    with embeddings_meta_path.open("r", encoding="utf-8") as f:
        meta = json.load(f)

    if not isinstance(meta, dict):
        raise ValueError("embeddings_meta.json must contain a top-level object")
    if "product_ids" not in meta or not isinstance(meta["product_ids"], list):
        raise ValueError("embeddings_meta.json must contain list field: product_ids")
    if "count" not in meta:
        raise ValueError("embeddings_meta.json must contain field: count")

    return matrix, meta


def validate_alignment(
    metadata: list[dict[str, Any]],
    embeddings: np.ndarray,
    embeddings_meta: dict[str, Any],
) -> None:
    metadata_count = len(metadata)
    embedding_rows = int(embeddings.shape[0])
    meta_count = int(embeddings_meta.get("count", -1))
    product_ids = embeddings_meta.get("product_ids", [])

    if embedding_rows != metadata_count:
        raise ValueError(
            f"Mismatch detected: embeddings rows={embedding_rows}, metadata count={metadata_count}"
        )

    if meta_count != metadata_count:
        raise ValueError(
            f"Mismatch detected: embeddings_meta count={meta_count}, metadata count={metadata_count}"
        )

    if len(product_ids) != metadata_count:
        raise ValueError(
            "Mismatch detected: embeddings_meta product_ids length="
            f"{len(product_ids)}, metadata count={metadata_count}"
        )

    metadata_product_ids = [item["product_id"] for item in metadata]
    if product_ids != metadata_product_ids:
        for idx, (meta_pid, data_pid) in enumerate(zip(product_ids, metadata_product_ids)):
            if meta_pid != data_pid:
                raise ValueError(
                    "Product ID order mismatch at index "
                    f"{idx}: embeddings_meta='{meta_pid}', metadata='{data_pid}'"
                )
        raise ValueError("Product ID alignment mismatch between embeddings_meta and metadata")


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise EnvironmentError(f"Missing required environment variable: {name}")
    return value


def embed_query(query: str) -> np.ndarray:
    endpoint = _require_env("AZURE_OPENAI_ENDPOINT")
    api_key = _require_env("AZURE_OPENAI_API_KEY")
    api_version = _require_env("AZURE_OPENAI_API_VERSION")
    deployment = _require_env("AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT")

    client = AzureOpenAI(
        azure_endpoint=endpoint,
        api_key=api_key,
        api_version=api_version,
    )

    response = client.embeddings.create(model=deployment, input=query)
    if not response.data:
        raise RuntimeError("Embedding API returned empty data for query")

    vector = response.data[0].embedding
    if not vector:
        raise RuntimeError("Embedding API returned empty embedding vector for query")

    return np.asarray(vector, dtype=np.float32)


def apply_filters(
    metadata: list[dict[str, Any]],
    *,
    category: str | None,
    gender: str | None,
    season: str | None,
    occasion: str | None,
) -> list[int]:
    candidate_indices: list[int] = []

    for idx, product in enumerate(metadata):
        if category and product.get("category_code") != category:
            continue
        if gender and product.get("gender") != gender:
            continue
        if season and season not in (product.get("season") or []):
            continue
        if occasion and occasion not in (product.get("occasion") or []):
            continue
        candidate_indices.append(idx)

    return candidate_indices


def cosine_similarity_search(
    query_vector: np.ndarray,
    embeddings: np.ndarray,
    candidate_indices: list[int],
    top_k: int,
) -> list[tuple[int, float]]:
    if embeddings.shape[1] != query_vector.shape[0]:
        raise ValueError(
            "Embedding dimension mismatch: "
            f"products={embeddings.shape[1]}, query={query_vector.shape[0]}"
        )

    if not candidate_indices:
        return []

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
    top_local = np.argsort(-scores)[:k]

    ranked: list[tuple[int, float]] = []
    for local_idx in top_local:
        global_idx = candidate_indices[int(local_idx)]
        score = float(scores[int(local_idx)])
        ranked.append((global_idx, score))
    return ranked


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Local vector search for FittingSpace products")
    parser.add_argument("--query", required=True, help="Search query text")
    parser.add_argument("--top-k", type=int, default=5, dest="top_k", help="Top K results")
    parser.add_argument(
        "--category",
        choices=["upper", "bottom", "overall"],
        default=None,
        help="Category filter",
    )
    parser.add_argument(
        "--gender",
        choices=["male", "female", "unisex"],
        default=None,
        help="Gender filter",
    )
    parser.add_argument(
        "--season",
        choices=["봄", "여름", "가을", "겨울", "사계절"],
        default=None,
        help="Season filter",
    )
    parser.add_argument(
        "--occasion",
        choices=["office", "daily", "date", "formal", "festival", "vacation"],
        default=None,
        help="Occasion filter",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    query = args.query.strip()
    if not query:
        raise ValueError("Query must not be empty")
    if args.top_k <= 0:
        raise ValueError("top_k must be greater than 0")

    project_root = Path(__file__).resolve().parents[1]
    metadata_path = project_root / "metadata" / "metadata.json"
    embeddings_path = project_root / "data" / "embeddings.npy"
    embeddings_meta_path = project_root / "data" / "embeddings_meta.json"

    load_dotenv(project_root / ".env")

    metadata = load_metadata(metadata_path)
    embeddings, embeddings_meta = load_embeddings(embeddings_path, embeddings_meta_path)
    validate_alignment(metadata, embeddings, embeddings_meta)

    filters = {
        "category": args.category,
        "gender": args.gender,
        "season": args.season,
        "occasion": args.occasion,
    }

    candidate_indices = apply_filters(
        metadata,
        category=args.category,
        gender=args.gender,
        season=args.season,
        occasion=args.occasion,
    )

    output: dict[str, Any] = {
        "query": query,
        "top_k": args.top_k,
        "filters": {k: v for k, v in filters.items() if v is not None},
        "results": [],
    }

    if not candidate_indices:
        output["message"] = "No products matched the provided filters."
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return

    query_vector = embed_query(query)
    ranked = cosine_similarity_search(query_vector, embeddings, candidate_indices, args.top_k)

    results: list[dict[str, Any]] = []
    for rank, (product_idx, score) in enumerate(ranked, start=1):
        product = metadata[product_idx]
        results.append(
            {
                "rank": rank,
                "product_id": product.get("product_id"),
                "name": product.get("name"),
                "category_code": product.get("category_code"),
                "score": round(score, 4),
                "style_tags": product.get("style_tags", []),
                "occasion": product.get("occasion", []),
            }
        )

    output["results"] = results
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
