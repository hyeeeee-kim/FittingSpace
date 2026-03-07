# FittingSpace Logging Pipeline PoC

PoC FastAPI service that:
- exposes `POST /chat` and `POST /chat/style`
- supports mock responses by default and optional Azure OpenAI responses
- emits structured events for chat and AI flow
- writes each event as a single JSON blob to Azure Blob Storage
- exposes `POST /events`, `GET /metrics/basic`, and `GET /health`
- includes a demo web UI at `GET /ui` (also served at `/`)

No raw user message text is stored in blobs or logs.

## Local Run

1. Create and activate virtual environment (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

2. Copy env file and set values:

```powershell
Copy-Item .env.example .env
```

or:

```bash
cp .env.example .env
```

Required env vars:
- `AZURE_STORAGE_CONNECTION_STRING`
- `API_KEY` when `AUTH_ENABLED=true`

Optional env vars:
- `BLOB_CONTAINER_NAME` (default: `fitting-logs`)
- `BLOB_PREFIX` (default: `poc/`)
- `AUTH_ENABLED` (default: `true`)
- `PORT` (default: `8000`)
- `LOG_LEVEL` (default: `INFO`)
- `BLOB_UPLOAD_TIMEOUT_SEC` (default: `5`)
- `MODEL_PROVIDER` (default: `mock`; allowed: `mock`, `azure_openai`)
- `FALLBACK_TO_MOCK` (default: `true`)
- `AZURE_OPENAI_TIMEOUT_SECONDS` (default: `15`)
- `AZURE_OPENAI_API_VERSION` (default: `2025-01-01-preview`)
- `AZURE_OPENAI_ENDPOINT` (required when `MODEL_PROVIDER=azure_openai`)
- `AZURE_OPENAI_API_KEY` (required when `MODEL_PROVIDER=azure_openai`)
- `AZURE_OPENAI_DEPLOYMENT` (required when `MODEL_PROVIDER=azure_openai`)

3. Run server:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

4. (Optional) Run tests in the virtual environment:

```powershell
$env:PYTHONPATH='.'
pytest -q
```

5. Open demo UI:

```bash
http://localhost:8000/ui
```

## Model Provider Modes

### Mock mode (default)
Use mock replies for stable demos and local validation.

```dotenv
MODEL_PROVIDER=mock
FALLBACK_TO_MOCK=true
```

### Azure OpenAI mode
Switch `/chat` and `/chat/style` to real Azure OpenAI responses.

```dotenv
MODEL_PROVIDER=azure_openai
AZURE_OPENAI_ENDPOINT=https://<your-resource>.openai.azure.com/
AZURE_OPENAI_API_KEY=<your-azure-openai-key>
AZURE_OPENAI_API_VERSION=2025-01-01-preview
AZURE_OPENAI_DEPLOYMENT=<your-deployment-name>
AZURE_OPENAI_TIMEOUT_SECONDS=15
FALLBACK_TO_MOCK=true
```

If `FALLBACK_TO_MOCK=true`, failed Azure calls automatically return a mock reply.
If `FALLBACK_TO_MOCK=false`, failed Azure calls return HTTP `502` from chat endpoints.
For Korean user messages, Azure mode is prompted to answer in Korean by default.

Never commit real secrets or API keys to this repository.

## GitHub Safety

- Keep real credentials only in `.env`. The repository should only include `.env.example`.
- Local runtime artifacts such as `result_*.json`, virtualenv files, caches, and `.pyc` files are ignored via `.gitignore`.
- Before pushing, verify `git status` does not include `.env` or other machine-local files.

## Dataset Notice

- This repository does not distribute third-party product images.
- Product images were intentionally excluded due to copyright and licensing constraints.
- The sample dataset included here is metadata-only and is provided for PoC development and demonstration purposes.

## API Endpoints

- `POST /chat`
  - text chat response (`reply`, `trace_id`, `request_id`, `session_id`, `latency_ms`)
  - emits 5 events on success
- `POST /chat/style`
  - multimodal style evaluation (text + SAS image URLs)
  - `images.user_outfit` is required (`product` and `tryon` optional)
  - emits 6 events on success (includes `fs.fit.style_scored`)
- `POST /events`
- `GET /metrics/basic`
- `GET /health`
- `GET /ui` and `/`

Response encoding note:
- `/chat` and `/chat/style` return `Content-Type: application/json; charset=utf-8`.
- This improves Korean text decoding in Windows PowerShell clients.

## Create Blob Container

Using Azure CLI:

```bash
az storage container create \
  --name fitting-logs \
  --connection-string "$AZURE_STORAGE_CONNECTION_STRING"
```

PowerShell:

```powershell
az storage container create --name fitting-logs --connection-string $env:AZURE_STORAGE_CONNECTION_STRING
```

## curl Examples

`POST /chat` (API key required if auth enabled):

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: change-me" \
  -d '{"message":"안녕하세요","user_id":"demo-user"}'
```

`POST /chat/style` (API key required if auth enabled):

```bash
curl -X POST http://localhost:8000/chat/style \
  -H "Content-Type: application/json" \
  -H "X-API-Key: change-me" \
  -d '{
    "message":"Evaluate this office outfit",
    "images":{"user_outfit":"https://example.blob.core.windows.net/images/outfit.jpg?<sas-token>"},
    "context":{"occasion":"office","season":"fall","gender":"unisex"}
  }'
```

`POST /events` single event:

```bash
curl -X POST http://localhost:8000/events \
  -H "Content-Type: application/json" \
  -H "X-API-Key: change-me" \
  -d '{
    "event_id":"11111111-1111-1111-1111-111111111111",
    "event_name":"fs.dx.manual_injected",
    "event_version":1,
    "occurred_at":"2026-03-03T12:00:00Z",
    "received_at":"2026-03-03T12:00:00Z",
    "trace_id":"22222222-2222-2222-2222-222222222222",
    "request_id":"manual-1",
    "payload":{"source":"curl"}
  }'
```

`GET /metrics/basic`:

```bash
curl http://localhost:8000/metrics/basic
```

## Event and Blob Notes

- Event name must start with one of:
  - `fs.shop`
  - `fs.fit`
  - `fs.ai`
  - `fs.chat`
  - `fs.dx`
- Blob name format:
  - `{prefix}{YYYY-MM-DD}/evt_{event_name_sanitized}_{HHMMSS}_{event_id}.json`
- Sanitization:
  - event name `.` replaced with `-`
  - only `[a-zA-Z0-9-_]` retained in event name section
  - blob names are ASCII-only
- Payload is UTF-8 JSON; raw user message text is never persisted.
- Raw assistant reply text is never persisted.
- Image URLs are never persisted in event payloads.

## PowerShell Quick Test

`POST /chat`:

```powershell
$body = @{ message = "Recommend a style for my outfit" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8000/chat" -Method Post -ContentType "application/json" -Body $body
```

`POST /chat/style`:

```powershell
$body = @{
  message = "Please evaluate this outfit style"
  images = @{ user_outfit = "<sas-url>" }
  context = @{ occasion = "office"; season = "fall"; gender = "unisex" }
} | ConvertTo-Json -Depth 10
Invoke-RestMethod -Uri "http://127.0.0.1:8000/chat/style" -Method Post -ContentType "application/json" -Body $body
```

## Demo Recording Script (3 Steps)

1. Start service and confirm probe:
   - `GET /health` returns `{"status":"ok"}`.
2. Send 2-3 `POST /chat` requests with different languages (`ko`, `en`) and show successful responses.
3. Show Azure container path `poc/YYYY-MM-DD/` and `GET /metrics/basic` counts increasing.

## Deployment Notes (App Service / Container Apps)

- Set `PORT` env var and run on `0.0.0.0`.
- Set all secrets/config via environment variables.
- Keep `GET /health` as the readiness/liveness probe endpoint.
- Ensure `API_KEY` is set when `AUTH_ENABLED=true`.
- Configure `AZURE_STORAGE_CONNECTION_STRING`, `BLOB_CONTAINER_NAME`, `BLOB_PREFIX` in platform settings.
