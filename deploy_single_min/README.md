# deploy_single_min

User-facing Flask application for the FittingSpace demo.

It combines a static storefront UI with API endpoints for assistant features,
blob-backed artifacts, studio flows, and photo try-on integration.

## Scope

Current user-visible features:

- Product catalog and product detail pages
- FitStream Studio page
- Photo try-on flow
- FitMate side panel and popup page
- Assistant BFF endpoints
- Telemetry forwarding to `azure_functions_telemetry`

## Directory Layout

```text
deploy_single_min/
  README.md
  docs/
    api/
    architecture/
    frontend/
    handoff/
    project/
    testing/
  mvp_api/
    app.py
    assistant_gateway.py
    decart_service.py
    job_manager.py
    pipeline.py
    realtime_manager.py
    schemas.py
    settings.py
    photo_tryon_service.py
    storage.py
    telemetry_gateway.py
  runtime/
    catalog/
    jobs/
    logs/
    models/
    overlays/
    realtime/
  web/
    index.html
    detail.html
    studio.html
    fitmate.html
    script.js
  requirements.txt
  run.py
```

## Main Responsibilities

- Serve the UI under `/ui/`
- Expose product and try-on APIs
- Proxy assistant requests to `fittingspace_llm`
- Upload and fetch artifacts from local storage or Azure Blob
- Emit telemetry to the Azure Functions collector when configured
  - photo try-on state events
  - sampled realtime session/frame metrics for Stream Analytics

## Main API Groups

- Health and config
  - `GET /health`
  - `GET /v1/config`
- Product and catalog
  - `GET /v1/products`
  - `GET /v1/products/<product_code>`
- Studio and realtime
  - `POST /v1/realtime/start`
  - `POST /v1/realtime/<session_id>/frame`
  - `POST /v1/realtime/<session_id>/stop`
  - `POST /v1/decart/client-token`
- Photo try-on
  - `POST /v1/photo/segment`
  - `POST /v1/photo/fit`
  - `POST /v1/photo/qwen`
- Assistant BFF
  - `GET /v1/assistant/health`
  - `POST /v1/assistant/chat`
  - `POST /v1/assistant/recommend`
  - `POST /v1/assistant/orchestrate`
  - `POST /v1/assistant/uploads/style-image`
  - `POST /v1/assistant/style`

## Local Run

```powershell
cd C:\Users\NS\FS_integration\deploy_single_min
python -m venv .venv_local
.\.venv_local\Scripts\Activate.ps1
pip install -r requirements.txt
python -m flask --app run:app run --host 127.0.0.1 --port 8000
```

Minimal environment example:

```dotenv
LLM_INTERNAL_BASE_URL=http://127.0.0.1:8100
LLM_INTERNAL_API_KEY=change-me-internal
TELEMETRY_COLLECT_URL=http://127.0.0.1:7072/api/events/collect
TELEMETRY_TIMEOUT_SEC=3
```

## Related Documentation

- Project overview: [docs/project/PROJECT_OVERVIEW.md](docs/project/PROJECT_OVERVIEW.md)
- System architecture: [docs/architecture/SYSTEM_ARCHITECTURE.md](docs/architecture/SYSTEM_ARCHITECTURE.md)
- Module overview: [docs/architecture/MODULE_OVERVIEW.md](docs/architecture/MODULE_OVERVIEW.md)
- Integration pipeline: [docs/architecture/INTEGRATION_PIPELINE.md](docs/architecture/INTEGRATION_PIPELINE.md)
- Deployment architecture: [docs/architecture/DEPLOYMENT_ARCHITECTURE.md](docs/architecture/DEPLOYMENT_ARCHITECTURE.md)
- API contract: [docs/api/API_CONTRACT.md](docs/api/API_CONTRACT.md)
- Web UI flow: [docs/frontend/WEBUI_FLOW.md](docs/frontend/WEBUI_FLOW.md)
- Test scenarios: [docs/testing/TEST_SCENARIOS.md](docs/testing/TEST_SCENARIOS.md)
- Agent handoff: [docs/handoff/AGENT_HANDOFF.md](docs/handoff/AGENT_HANDOFF.md)

## Notes

- `web/script.js` contains most client-side routing, FitMate state, and telemetry hooks.
- `mvp_api/app.py` is the main Flask entry point.
- Blob-backed uploads and try-on outputs are part of the production-oriented flow.
- Realtime telemetry is sampled at the same 1-second cadence used for session log persistence.
- Some runtime subdirectories such as capture or assistant upload blobs may be created on demand depending on storage mode and exercised features.
