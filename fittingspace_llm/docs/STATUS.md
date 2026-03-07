# FittingSpace PoC Status

## Progress Update (2026-03-06)

## Completion Status
- FastAPI service and lifecycle wiring: **Done**
- `POST /chat` endpoint: **Done**
- `POST /chat/style` multimodal endpoint: **Done**
- `POST /recommend` retrieval endpoint: **Done**
- `POST /recommend` coordinate-set outfit engine: **Done**
- `POST /chat/orchestrate` thin intent router + hybrid flow: **Done**
- Deterministic intent routing (`chat|style|recommend|hybrid`): **Done**
- Hybrid orchestration (`style -> recommend`): **Done**
- Azure OpenAI integration (`openai>=1.0.0`): **Done**
- Dual provider runtime (`MODEL_PROVIDER=mock|azure_openai`): **Done**
- Azure Blob event logging (one event = one blob): **Done**
- Privacy policy enforcement (no raw user/reply/image URL in events): **Done**
- UTF-8 response charset headers: **Done**
- Local embedding build/search scripts: **Done**

## Working Architecture

```text
User / Client
  ->
Web UI or API Caller
  ->
FastAPI LLM Service
  ->
Orchestration Layer (/chat/orchestrate)
  - rule-based intent routing
  - hybrid style->recommend flow
  ->
Azure OpenAI
  - chat/style generation
  - query embeddings for retrieval
  ->
Local Vector Assets
  - metadata/metadata.json
  - data/embeddings.npy
  - data/embeddings_meta.json
  ->
Azure Blob Storage
  - events only
  - product image SAS URL generation
```

## Endpoint Snapshot
- `POST /chat`
  - text chat
  - emits 5 chat/AI events on success
- `POST /chat/style`
  - multimodal style analysis
  - `images.user_outfit` required
  - emits 6 events on success
- `POST /recommend`
  - retrieval-first recommendation
  - `mode=single|overall|outfit`
  - `mode=outfit` returns ranked `coordinate_sets`
- `POST /chat/orchestrate`
  - additive endpoint
  - routes into `chat|style|recommend|hybrid`
  - `hybrid` returns `{style, recommendation, summary}` inside common envelope

## Event Flows

### `/chat` (success)
1. `fs.chat.session_started`
2. `fs.chat.user_message_sent`
3. `fs.ai.generation_started`
4. `fs.ai.generation_succeeded`
5. `fs.chat.assistant_message_received`

### `/chat/style` (success)
1. `fs.chat.session_started`
2. `fs.chat.user_message_sent`
3. `fs.ai.generation_started`
4. `fs.ai.generation_succeeded`
5. `fs.chat.assistant_message_received`
6. `fs.fit.style_scored`

### `/chat/orchestrate` (safe orchestration events)
- always: `fs.chat.intent_routed`
- hybrid only:
  - `fs.chat.hybrid_started`
  - `fs.chat.hybrid_succeeded` or `fs.chat.hybrid_failed`

Allowed orchestration payload examples:
- `routed_intent`, `has_image`, `image_roles`, `top_k`, `mode`
- `extracted_filter_keys`, `latency_ms`, `recommendation_hit_count`, `style_score`, `error_type`

Forbidden in orchestration payloads:
- raw user message text
- raw assistant reply text
- image URLs

## Runtime Modes
- `MODEL_PROVIDER=mock`
  - deterministic PoC mode for tests and demos
- `MODEL_PROVIDER=azure_openai`
  - real Azure OpenAI calls for `/chat` and `/chat/style`
  - fallback behavior follows `FALLBACK_TO_MOCK`
- `/recommend` and orchestrated recommend path use Azure embedding deployment for query vectors

## Validation Snapshot
- Automated tests: `python -m pytest -q`
- Result: **44 passed**
- Includes:
  - intent router unit tests
  - orchestrate API tests (chat/style/recommend/hybrid)
  - safe event payload/no-leak checks
  - recommend coordinate engine tests
  - existing chat/style/ui/text-fix regression tests

## Current Limitation (Data Density)
- Catalog size is still small (20 products).
- Bottom/occasion slices remain sparse for some outfit intents.
- Coordinate quality is currently data-limited more than algorithm-limited.

## Next Data-Focused Actions
1. Expand sparse slices first (`bottom x office/formal/date`, then gender gaps).
2. Normalize metadata tokens (`style_tags`, `style_keywords`, `match`, `color`, `fit`).
3. Track deterministic quality deltas with a fixed benchmark query set.
