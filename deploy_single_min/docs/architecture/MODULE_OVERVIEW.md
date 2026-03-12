# MODULE_OVERVIEW

## Purpose

`deploy_single_min` is the user-facing Flask application in this workspace.
It serves the storefront UI, runs local analysis flows, proxies assistant calls
to `fittingspace_llm`, and forwards selected telemetry to
`azure_functions_telemetry`.

## Top-Level Layout

```text
deploy_single_min/
  docs/
  mvp_api/
  runtime/
  web/
  README.md
  requirements.txt
  run.py
```

## `mvp_api/`

### `app.py`

Main Flask entry point.

Primary responsibilities:

- register all HTTP routes
- serve `/ui/` static pages
- expose product, realtime, photo try-on, and assistant APIs
- coordinate artifact storage and response shaping
- emit telemetry for photo and sampled realtime flows

Key route groups:

- `GET /health`, `GET /v1/config`
- `GET /v1/products`, `GET /v1/products/<product_code>`
- `POST /v1/realtime/start`
- `POST /v1/realtime/<session_id>/frame`
- `POST /v1/realtime/<session_id>/stop`
- `POST /v1/photo/segment`
- `POST /v1/photo/fit`
- `POST /v1/photo/qwen`
- `GET /v1/assistant/health`
- `POST /v1/assistant/chat`
- `POST /v1/assistant/recommend`
- `POST /v1/assistant/orchestrate`
- `POST /v1/assistant/uploads/style-image`
- `POST /v1/assistant/style`

### `assistant_gateway.py`

HTTP client wrapper for the internal `fittingspace_llm` service.

Responsibilities:

- health probing
- `/chat`, `/recommend`, `/chat/orchestrate`, and `/chat/style` calls
- timeout separation by endpoint
- upstream error normalization into `AssistantServiceError`

### `telemetry_gateway.py`

HTTP client wrapper for `azure_functions_telemetry`.

Responsibilities:

- send canonical telemetry events to `/api/events/collect`
- keep BFF route handlers decoupled from collector HTTP details

### `settings.py`

Environment-driven runtime configuration for:

- storage backend and blob settings
- assistant upstream base URL and API key
- telemetry collector URL and timeout
- Decart and photo try-on integration settings

### `storage.py`

`ArtifactStore` implementation for local filesystem and Azure Blob modes.

Responsibilities:

- read product catalog JSON
- save runtime logs, overlays, and JSON artifacts
- upload and download blob-backed artifacts
- build public URLs or SAS-backed access paths when needed

### `pipeline.py`

Local body, face, and emotion analysis pipeline.

Produces:

- classification outputs
- quality flags
- flattened numeric metrics
- optional debug overlays and logs

### `photo_tryon_service.py`

Photo try-on integration layer.

Responsibilities:

- segmentation
- CatVTON invocation
- Qwen invocation
- background image handling

### `decart_service.py`

Handles Decart session creation and client token flows used by the studio UI.

### `schemas.py`

Pydantic models for Flask response payloads.

### `job_manager.py`

Legacy asynchronous analyze workflow support. The current main path is the
direct route handling in `app.py`, but this file still exists in the project.

### `realtime_manager.py`

Legacy extracted realtime manager implementation. The active runtime path is the
in-memory session flow inside `app.py`, but this module remains as a reference.

## `web/`

### `index.html`

Catalog landing page.

### `detail.html`

Product detail and try-on page.

### `studio.html`

FitStream Studio page for realtime analysis and Decart integration.

### `fitmate.html`

Dedicated FitMate popup workspace for assistant chat, style review, and
recommendation display.

### `script.js`

Primary frontend controller script.

Responsibilities:

- common page bootstrapping
- product and catalog data loading
- FitMate panel and popup state management
- chat, recommend, orchestrate, and style flows
- style image upload and result rendering

### `style.css`

Shared styling for storefront pages, studio, and FitMate surfaces.

### `app-config.js`

Frontend configuration and preset values.

## `runtime/`

Current runtime directories observed in the repository:

- `runtime/catalog/`
  - product catalog source JSON
- `runtime/jobs/`
  - queued or completed job artifacts
- `runtime/logs/`
  - analysis JSON logs
- `runtime/models/`
  - local model assets
- `runtime/overlays/`
  - generated debug overlays
- `runtime/realtime/`
  - realtime session logs

Additional runtime directories may be created on demand depending on the
enabled flows and selected storage backend.

## External Dependencies

- `fittingspace_llm`
- Azure Blob Storage
- `azure_functions_telemetry`
- Decart
- CatVTON
- Qwen

## Reading Order

1. Start from `app.py` for the active HTTP surface.
2. Follow `assistant_gateway.py`, `telemetry_gateway.py`, and `storage.py` for
   external integration boundaries.
3. Check `pipeline.py` and `photo_tryon_service.py` for the heavier domain logic.
4. Use `web/script.js` to understand browser-side orchestration.
