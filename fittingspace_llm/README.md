# fittingspace_llm

Internal FastAPI service for the FittingSpace assistant layer.

It provides chat, style review, recommendation, and orchestration endpoints,
emits safe event blobs, and exposes lightweight health and metrics endpoints for
local validation.

No raw user message text is stored in blobs or logs.

## Current Scope

- `POST /chat`
- `POST /chat/style`
- `POST /recommend`
- `POST /chat/orchestrate`
- `POST /events`
- `GET /metrics/basic`
- `GET /health`
- `GET /ui` and `/`

Current orchestration intents:

- `chat`
- `style`
- `recommend`
- `hybrid`

## Project Layout

```text
fittingspace_llm/
  app/
    api/
    core/
    schemas/
    services/
  data/
  docs/
  metadata/
  picture/
  scripts/
  tests/
  AGENTS.md
  Dockerfile
  README.md
  requirements.txt
  requirements-dev.txt
```

Directory notes:

- `app/api/`
  - FastAPI routes for chat, style, recommend, orchestrate, events, and UI
- `app/services/`
  - LLM client, event logger, recommendation engine, intent router, and storage integrations
- `data/`
  - embedding arrays and metadata used by local recommendation flows
- `metadata/`
  - additional local vector/search assets
- `docs/`
  - design notes, API references, architecture decisions, and session summaries
- `scripts/`
  - helper scripts such as embedding build and product search
- `picture/`
  - optional local image assets used during manual testing
- `tests/`
  - unit and API tests

## Local-Only Artifacts

The current directory also contains machine-local or generated files that are
not the deployable source of truth:

- `.env`
- `.pytest_cache/`
- `.tmp_py314_wheels_check/`
- `result_chat.json`
- `result_style.json`

## Local Run

```powershell
cd C:\Users\NS\FS_integration\fittingspace_llm
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

If this service is used behind `deploy_single_min`, it is typically run on port
`8100` instead:

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8100
```

## Important Settings

Required or commonly used environment variables:

- `AZURE_STORAGE_CONNECTION_STRING`
- `API_KEY` when `AUTH_ENABLED=true`
- `AUTH_ENABLED`
- `MODEL_PROVIDER`
- `FALLBACK_TO_MOCK`
- `AZURE_OPENAI_ENDPOINT`
- `AZURE_OPENAI_API_KEY`
- `AZURE_OPENAI_DEPLOYMENT`
- `AZURE_OPENAI_API_VERSION`
- `AZURE_OPENAI_TIMEOUT_SECONDS`
- `BLOB_CONTAINER_NAME`
- `BLOB_PREFIX`

## Runtime Modes

- `MODEL_PROVIDER=mock`
  - deterministic local PoC mode
- `MODEL_PROVIDER=azure_openai`
  - real Azure OpenAI calls for `/chat` and `/chat/style`

`/recommend` and the recommend/hybrid orchestration path use local embeddings
and retrieval assets under `data/` and `metadata/`.

## Endpoint Snapshot

### `POST /chat`

- text chat response
- emits 5 safe chat/AI events on success

### `POST /chat/style`

- multimodal style review
- `images.user_outfit` required
- emits 6 safe events on success, including `fs.fit.style_scored`

### `POST /recommend`

- retrieval-first recommendation
- supports `mode=single|overall|outfit`
- `mode=outfit` returns ranked coordinate sets

### `POST /chat/orchestrate`

- additive orchestration endpoint
- routes into `chat|style|recommend|hybrid`
- `hybrid` runs `style -> recommend`

### `POST /events`

- accepts already-shaped event envelopes

### `GET /metrics/basic`

- returns in-memory counters for local verification

### `GET /health`

- readiness probe

## Event Safety Notes

- event names must start with `fs.shop`, `fs.fit`, `fs.ai`, `fs.chat`, or `fs.dx`
- blob names are ASCII-safe
- raw user message text is never persisted
- raw assistant reply text is never persisted
- image URLs are never persisted in event payloads

## Quick Test

```powershell
$env:PYTHONPATH='.'
pytest -q
```

Minimal chat example:

```powershell
$body = @{ message = "Hello" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8000/chat" -Method Post -ContentType "application/json" -Headers @{ "X-API-Key" = "change-me" } -Body $body
```

Minimal orchestrate example:

```powershell
$body = @{
  message = "Recommend items that match this outfit"
  top_k = 3
  images = @{ user_outfit = "<sas-url>" }
} | ConvertTo-Json -Depth 10
Invoke-RestMethod -Uri "http://127.0.0.1:8000/chat/orchestrate" -Method Post -ContentType "application/json" -Headers @{ "X-API-Key" = "change-me" } -Body $body
```

## Related Docs

- [docs/STATUS.md](docs/STATUS.md)
- [docs/INTEGRATION_LLM.md](docs/INTEGRATION_LLM.md)
- [docs/ORCHESTRATION_API.md](docs/ORCHESTRATION_API.md)
- [docs/RAG_API.md](docs/RAG_API.md)
- [docs/STORAGE_STRUCTURE.md](docs/STORAGE_STRUCTURE.md)
