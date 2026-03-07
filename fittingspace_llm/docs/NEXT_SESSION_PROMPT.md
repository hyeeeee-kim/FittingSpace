# Next Session Prompt

You are continuing development of the FittingSpace PoC LLM service.

## Current Architecture
User
-> Web UI or API Caller
-> FastAPI LLM Service
-> Azure OpenAI
  - chat/style generation (`MODEL_PROVIDER=azure_openai`)
  - query embeddings for recommendation retrieval
-> Local Vector Assets (`metadata/metadata.json`, `data/embeddings.npy`, `data/embeddings_meta.json`)
-> Azure Blob Storage
  - event blobs
  - server-side SAS URL generation for recommendation images

## Implemented Endpoints
- `POST /chat`
- `POST /chat/style`
- `POST /recommend`
- `POST /chat/orchestrate` (additive)

## `/chat/orchestrate` Contract
- Common envelope response:
  - `trace_id`, `request_id`, `intent`, `latency_ms`, `data`
- Intents:
  - `chat`
  - `style`
  - `recommend`
  - `hybrid`
- Hybrid data shape:
  - `{ style, recommendation, summary }`

Routing rules:
- image + recommendation keyword -> hybrid
- image only -> style
- recommendation keyword only -> recommend
- else -> chat

Validation rules:
- `top_k <= 0` -> 400
- invalid `mode` -> 400
- style/hybrid without `images.user_outfit` -> 400

## Event Logging Design
- one event = one blob
- safe orchestration events:
  - `fs.chat.intent_routed`
  - `fs.chat.hybrid_started`
  - `fs.chat.hybrid_succeeded`
  - `fs.chat.hybrid_failed`
- do not store raw message/reply/image URL in payloads

## Important Constraints (Must Keep)
- AUTH/API key behavior unchanged
- UTF-8 Korean response behavior unchanged
- mojibake normalization behavior unchanged
- no raw message persistence in events
- no raw assistant reply persistence in events
- no image URL persistence in events

## Current Test Snapshot
- `python -m pytest -q`
- **44 passed**

## Suggested Next Tasks
1. Data densification first (`bottom x office/formal/date`, then gender gaps).
2. Metadata normalization for retrieval consistency.
3. Add small benchmark set and measure top-k coordinate quality deltas.
4. Tune scoring weights by occasion profile (office/date/festival).
5. Add optional orchestrate metrics dashboard fields (safe metadata only).
