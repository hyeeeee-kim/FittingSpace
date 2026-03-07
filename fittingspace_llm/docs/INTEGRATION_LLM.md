# LLM Integration Guide

## Overview
This service currently supports:
- `POST /chat` (text)
- `POST /chat/style` (text + image URLs)
- `POST /recommend` (retrieval-first recommendation)
- `POST /chat/orchestrate` (thin intent routing + hybrid flow)

Provider modes:
- `MODEL_PROVIDER=mock`
- `MODEL_PROVIDER=azure_openai`

`/recommend` retrieval uses Azure OpenAI embeddings deployment.

## Architecture

```text
Client
  -> FastAPI
     -> /chat | /chat/style | /recommend | /chat/orchestrate
  -> Azure OpenAI
     - chat/style generation (provider-dependent)
     - query embeddings for retrieval
  -> Local vector assets
  -> Azure Blob Storage (event logging)
```

## Dependency
- `openai>=1.0.0`

## Environment Variables

### Provider selection
- `MODEL_PROVIDER=mock|azure_openai`
- `FALLBACK_TO_MOCK=true|false`

### Azure OpenAI
- `AZURE_OPENAI_ENDPOINT`
- `AZURE_OPENAI_API_KEY`
- `AZURE_OPENAI_API_VERSION`
- `AZURE_OPENAI_DEPLOYMENT`
- `AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT`
- `AZURE_OPENAI_TIMEOUT_SECONDS`

### Azure Storage
- `AZURE_STORAGE_CONNECTION_STRING` (event blobs)
- `AZURE_STORAGE_ACCOUNT_KEY` (recommendation image SAS)
- `BLOB_CONTAINER_NAME`
- `BLOB_PREFIX`

## Endpoint Behavior

### `POST /chat`
- Uses existing chat generation path.
- Response shape:
  - `reply`, `trace_id`, `request_id`, `session_id`, `latency_ms`

### `POST /chat/style`
- Input: `message`, `images`, optional `context`
- `images.user_outfit` required
- `images.product` and `images.tryon` optional
- Returns stable structured style JSON

### `POST /recommend`
- Retrieval-first behavior, deterministic ranking
- Modes:
  - `single`
  - `overall`
  - `outfit` (ranked coordinate sets)
- Adds server-generated read-only SAS URLs

### `POST /chat/orchestrate`
- Additive orchestrator endpoint
- Intent routing:
  - image + recommendation keyword -> `hybrid`
  - image only -> `style`
  - recommendation keyword only -> `recommend`
  - otherwise -> `chat`
- `hybrid` executes style first, then recommendation
- Returns common envelope:
  - `trace_id`, `request_id`, `intent`, `latency_ms`, `data`

## Event Logging

### Existing flows
- `/chat`: 5 events on success
- `/chat/style`: 6 events on success

### Orchestration events
- `fs.chat.intent_routed`
- `fs.chat.hybrid_started`
- `fs.chat.hybrid_succeeded`
- `fs.chat.hybrid_failed`

Payload policy:
- safe metadata only
- never store raw user message/reply/image URL

## Korean/Mojibake Handling
- User-facing strings are normalized before return.
- JSON responses keep UTF-8 charset:
  - `application/json; charset=utf-8`

## Failure Handling
- Provider failure:
  - `FALLBACK_TO_MOCK=true`: fallback path
  - `FALLBACK_TO_MOCK=false`: HTTP 502 on chat/style/orchestrate(style/hybrid path)
- Event upload failure:
  - HTTP 503 where event upload is part of request path

## Quality Note
- Current recommendation quality is data-density bounded due small catalog size.
- Next quality gains are expected mainly from catalog densification.
