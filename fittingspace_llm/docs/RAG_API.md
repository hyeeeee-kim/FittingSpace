# RAG API Reference (PoC)

## Overview
This document describes retrieval-related APIs in the current PoC:
- `POST /recommend`
- `POST /chat/orchestrate` (recommend/hybrid path integration)

The recommendation path remains retrieval-first and deterministic.
No LLM-generated ranking explanation is used in scoring.

## 1) `POST /recommend`

### Endpoint
- Method: `POST`
- Path: `/recommend`
- Auth: `X-API-Key` when `AUTH_ENABLED=true`
- Request Content-Type: `application/json`
- Response Content-Type: `application/json; charset=utf-8`

### Request Schema
```json
{
  "query": "봄 남성 출근룩 추천",
  "mode": "outfit",
  "top_k": 3,
  "filters": {
    "gender": "male",
    "season": "봄",
    "occasion": "office"
  }
}
```

### Fields
- `query` (required): non-empty string
- `mode` (optional): `single | overall | outfit` (default `single`)
- `top_k` (optional): integer, must be `> 0` (default `5`)
- `filters` (optional):
  - `category`: `upper | bottom | overall`
  - `gender`: `male | female | unisex`
  - `season`: `봄 | 여름 | 가을 | 겨울 | 사계절`
  - `occasion`: `office | daily | date | formal | festival | vacation`

### Mode Behavior
- `single`
  - filtered retrieval
  - returns top-k in `results`
- `overall`
  - forces `category=overall`
  - returns top-k in `results`
- `outfit`
  - ignores incoming `filters.category`
  - retrieves upper/bottom/overall candidate pools
  - builds coordinate combinations and scores with deterministic weighted rules
  - diversity-aware reranking + sparse fallback
  - returns top-k in `coordinate_sets`

### `mode=single|overall` Response
```json
{
  "query": "봄 출근룩 상의 추천",
  "mode": "single",
  "top_k": 5,
  "filters": {
    "category": "upper",
    "gender": "male",
    "season": "봄",
    "occasion": "office"
  },
  "results": [
    {
      "rank": 1,
      "product_id": "upper_001",
      "name": "옥스포드 셔츠",
      "category_code": "upper",
      "category_label": "상의",
      "score": 0.8421,
      "style_tags": ["미니멀", "오피스"],
      "occasion": ["office", "daily"],
      "thumbnail_url": "<sas-url>",
      "images": [
        {
          "container": "products",
          "blob": "upper_001/product_01.jpg",
          "role": "product",
          "sas_url": "<sas-url>"
        }
      ]
    }
  ]
}
```

### `mode=outfit` Response
```json
{
  "query": "봄 남성 출근룩 추천",
  "mode": "outfit",
  "top_k": 3,
  "filters": {
    "gender": "male",
    "season": "봄",
    "occasion": "office"
  },
  "coordinate_sets": [
    {
      "rank": 1,
      "score": 0.8123,
      "score_breakdown": {
        "query_relevance": 0.31,
        "occasion": 0.12,
        "season": 0.10,
        "style_coherence": 0.11,
        "formality": 0.08,
        "fit_compatibility": 0.07,
        "color_compatibility": 0.08,
        "diversity_penalty": -0.02
      },
      "type": "separate",
      "upper": {},
      "bottom": {},
      "overall": null,
      "reason_tags": ["office_match", "spring_match", "formal_balance"]
    },
    {
      "rank": 2,
      "score": 0.7681,
      "score_breakdown": {
        "query_relevance": 0.29,
        "occasion": 0.11,
        "season": 0.09,
        "style_coherence": 0.10,
        "formality": 0.09,
        "fit_compatibility": 0.06,
        "color_compatibility": 0.07,
        "diversity_penalty": -0.01
      },
      "type": "overall",
      "upper": null,
      "bottom": null,
      "overall": {},
      "reason_tags": ["overall_fallback", "office_match"]
    }
  ],
  "debug": {
    "upper_candidate_count": 5,
    "bottom_candidate_count": 4,
    "overall_candidate_count": 2,
    "combination_count": 20
  },
  "upper_results": [],
  "bottom_results": []
}
```

Notes:
- `upper_results`/`bottom_results` are retained for backward compatibility.
- New clients should prioritize `coordinate_sets`.

### Retrieval Assets and Similarity
- Assets:
  - `metadata/metadata.json`
  - `data/embeddings.npy`
  - `data/embeddings_meta.json`
- Query embedding: Azure OpenAI embedding deployment (`AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT`)
- Similarity: cosine similarity via NumPy only
- Zero-vector safe handling is applied

### Image URL Policy
- Product blobs are private.
- Read-only SAS URLs are generated server-side.
- Expiry: 30 minutes
- Storage account: `3dt1stteam3`

### Error Handling
- HTTP 400
  - empty query
  - `top_k <= 0`
  - invalid mode
  - invalid filter values
- HTTP 500
  - missing/misaligned local assets
  - missing required Azure env vars
  - SAS generation failures
  - recommendation runtime failures

---

## 2) `POST /chat/orchestrate`

### Purpose
Thin deterministic router on top of existing flows.
Does not replace existing endpoints.

### Endpoint
- Method: `POST`
- Path: `/chat/orchestrate`
- Auth: same as existing API key policy
- Response Content-Type: `application/json; charset=utf-8`

### Request Schema
```json
{
  "message": "봄 남성 출근룩 추천",
  "images": {
    "user_outfit": "https://...",
    "product": "https://..."
  },
  "context": {
    "gender": "male",
    "season": "봄",
    "occasion": "office",
    "category": "upper"
  },
  "top_k": 5,
  "mode": "outfit"
}
```

### Intent Routing Rules
- image present + recommendation keyword -> `hybrid`
- image present only -> `style`
- recommendation keyword only -> `recommend`
- else -> `chat`

Image presence is true when any of `user_outfit`, `product`, `tryon` exists.

### Mode Inference (locked order)
1. explicit `mode`
2. `category == overall` (explicit/inferred)
3. full-look keyword (`코디`, `룩`, `outfit`, `coordinate`, `매치`)
4. default `single`

### Response Envelope
```json
{
  "trace_id": "...",
  "request_id": "...",
  "intent": "chat",
  "latency_ms": 123,
  "data": {}
}
```

- `chat|style|recommend`: pass-through style payload from existing service logic
- `hybrid`: `data = { style, recommendation, summary }`

### Hybrid Data Shape
```json
{
  "style": { "style_score": 8.2, "one_line": "..." },
  "recommendation": { "mode": "outfit", "coordinate_sets": [] },
  "summary": {
    "one_line": "...",
    "next_action": "..."
  }
}
```

### Orchestrate Validation and Errors
- HTTP 400
  - empty `message`
  - `top_k <= 0`
  - invalid `mode`
  - style/hybrid execution without `images.user_outfit`
- HTTP 502
  - downstream LLM provider failure
- HTTP 500
  - recommendation runtime failure / unexpected orchestration failure
- HTTP 503
  - event storage upload failure

### Orchestration Events (safe payload only)
- `fs.chat.intent_routed`
- `fs.chat.hybrid_started`
- `fs.chat.hybrid_succeeded`
- `fs.chat.hybrid_failed`

Forbidden fields in event payloads:
- raw user message text
- raw assistant text
- image URLs

## Required Environment Variables
- `AZURE_OPENAI_ENDPOINT`
- `AZURE_OPENAI_API_KEY`
- `AZURE_OPENAI_API_VERSION`
- `AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT`
- `AZURE_STORAGE_ACCOUNT_KEY`
