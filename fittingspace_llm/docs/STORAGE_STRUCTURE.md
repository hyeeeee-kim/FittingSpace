# Storage Structure (Implemented)

## Overview
This service persists events to Azure Blob Storage with one-event-per-blob.
Recommendation responses also generate short-lived SAS URLs for private product images.

## Runtime Configuration
| Env Var | Default | Purpose |
|---|---|---|
| `AZURE_STORAGE_CONNECTION_STRING` | none | Azure Storage connection |
| `BLOB_CONTAINER_NAME` | `fitting-logs` | Event container |
| `BLOB_PREFIX` | `poc/` | Event blob prefix |
| `BLOB_UPLOAD_TIMEOUT_SEC` | `5` | Upload timeout |
| `AZURE_STORAGE_ACCOUNT_KEY` | none | Account key for recommendation image SAS |

All runtime configuration is environment-driven.

## Container Behavior
- Container client is created lazily.
- On first upload, service attempts `create_container()`.
- `ResourceExistsError` is treated as normal.

## Blob Naming
Implemented format:

```text
{prefix}{YYYY-MM-DD}/evt_{event_name_sanitized}_{HHMMSS}_{event_id}.json
```

Example:

```text
poc/2026-03-06/evt_fs-chat-intent_routed_145203_11111111-1111-1111-1111-111111111111.json
```

## Prefix Sanitization (`BLOB_PREFIX`)
- Replace `\\` with `/`
- Trim whitespace
- Replace chars outside `[A-Za-z0-9/_-]` with `-`
- Collapse repeated `/`
- Remove leading `/`
- Ensure trailing `/` when non-empty

## Event Name Sanitization
Rules from `sanitize_event_name_for_blob()`:
- Replace `.` with `-`
- Replace chars outside `[A-Za-z0-9_-]` with `-`
- Collapse repeated `-`
- Trim edge `-`
- Fallback to `event` if empty
- Truncate to max length 80

## JSON Payload and Encoding
- Blob body is UTF-8 JSON
- Content type: `application/json; charset=utf-8`
- `overwrite=false` for immutable event logs

## Event Envelope Shape
Each blob stores one validated `EventEnvelope`:
- IDs/timing: `event_id`, `trace_id`, `request_id`, `occurred_at`, `received_at`
- Context: `session_id`, `language`, `platform`, `locale`
- Privacy: `privacy`
- Payload: safe metadata only

## Privacy Constraints
Forbidden in stored payloads:
- raw user message text
- raw assistant reply text
- image URLs

Allowed examples:
- lengths, counts, flags, score/confidence, latency, token usage
- orchestration metadata (`routed_intent`, `image_roles`, `top_k`, `mode`, `error_type`)

## Orchestration Event Set
- `fs.chat.intent_routed`
- `fs.chat.hybrid_started`
- `fs.chat.hybrid_succeeded`
- `fs.chat.hybrid_failed`

## Failure Semantics
`StorageUploadError` can occur for:
- missing connection string
- timeout
- Azure SDK errors

API behavior:
- `/chat`, `/chat/style`, `/chat/orchestrate`: `503` when required event upload fails
- `/events`: partial accept/reject per item
- `/recommend`: may return `500` when SAS generation fails due to storage key/config issues
