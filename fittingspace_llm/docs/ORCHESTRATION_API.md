# Orchestration API Reference

## Endpoint
- Method: `POST`
- Path: `/chat/orchestrate`
- Auth: same API-key policy as existing endpoints
- Response Content-Type: `application/json; charset=utf-8`

## Purpose
Additive thin orchestration layer.
Routes a single request to one of:
- `chat`
- `style`
- `recommend`
- `hybrid` (`style -> recommend`)

## Request Schema
```json
{
  "message": "봄 남성 출근룩 추천",
  "images": {
    "user_outfit": "https://...",
    "product": "https://...",
    "tryon": "https://..."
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

Fields:
- `message`: required, non-empty
- `images`: optional
- `context`: optional hint override object
- `top_k`: optional, default 5, must be > 0
- `mode`: optional (`single|overall|outfit`)

## Routing Rules
- image present + recommendation keyword -> `hybrid`
- image present only -> `style`
- recommendation keyword only -> `recommend`
- else -> `chat`

Image present when any exists:
- `images.user_outfit`
- `images.product`
- `images.tryon`

## Mode Inference Rules (locked)
1. explicit `mode`
2. explicit/inferred `category=overall`
3. full-look keyword (`코디`, `룩`, `outfit`, `coordinate`, `매치`)
4. default `single`

## Response Envelope
```json
{
  "trace_id": "...",
  "request_id": "...",
  "intent": "hybrid",
  "latency_ms": 321,
  "data": {
    "style": { "style_score": 8.2, "one_line": "..." },
    "recommendation": { "mode": "outfit", "coordinate_sets": [] },
    "summary": {
      "one_line": "...",
      "next_action": "..."
    }
  }
}
```

Non-hybrid paths keep pass-through style payload in `data` from existing services.

## Validation Rules
- `top_k <= 0` -> HTTP 400
- invalid `mode` -> HTTP 400
- style/hybrid execution without `images.user_outfit` -> HTTP 400

## Error Mapping
- provider failure -> HTTP 502
- recommendation runtime failure -> HTTP 500
- event storage failure -> HTTP 503

## Orchestration Events
- `fs.chat.intent_routed`
- `fs.chat.hybrid_started`
- `fs.chat.hybrid_succeeded`
- `fs.chat.hybrid_failed`

Allowed payload examples:
- `routed_intent`, `has_image`, `image_roles`, `top_k`, `mode`
- `extracted_filter_keys`, `latency_ms`, `recommendation_hit_count`, `style_score`, `error_type`

Forbidden payload data:
- raw user message text
- raw assistant text
- image URLs
