# FS_integration

Integrated workspace for the FittingSpace demo stack.

This repository currently contains three active subprojects:

- `deploy_single_min`
  - User-facing Flask app and static web UI
  - Product catalog, detail page, studio, photo try-on, and FitMate BFF
- `fittingspace_llm`
  - FastAPI-based internal AI service
  - Chat, recommend, orchestrate, style review, and event logging
- `azure_functions_telemetry`
  - Azure Functions telemetry pipeline
  - HTTP event collection, blob-trigger forwarding, and ops summary jobs

## System Overview

```text
Browser
  -> deploy_single_min
     -> fittingspace_llm
     -> Azure Blob Storage
     -> Decart / CatVTON / Qwen
     -> azure_functions_telemetry
        -> Event Hub
        -> Azure SQL
        -> Power BI / webhook alerts
```

The browser does not call `fittingspace_llm` directly. Public UI traffic goes
through `deploy_single_min`, which also forwards selected telemetry events to
`azure_functions_telemetry`.

## Repository Map

```text
FS_integration/
  README.md
  DOCS_INDEX.md
  deploy_single_min/
    README.md
    docs/
    mvp_api/
    runtime/
    web/
  fittingspace_llm/
    README.md
    app/
    data/
    docs/
    metadata/
    picture/
    scripts/
    tests/
  azure_functions_telemetry/
    README.md
    .data/
    docs/
    function_app.py
    shared/
    sql/
    stream_analytics/
    tests/
```

## Recommended Local Startup Order

1. `azure_functions_telemetry`
2. `fittingspace_llm`
3. `deploy_single_min`

Common local URLs:

- UI: `http://127.0.0.1:8000/ui/`
- Internal LLM API: `http://127.0.0.1:8100`
- Telemetry HTTP trigger: `http://127.0.0.1:7072/api/events/collect`

## Project Entry Points

- Root docs index: [DOCS_INDEX.md](DOCS_INDEX.md)
- Web app: [deploy_single_min/README.md](deploy_single_min/README.md)
- LLM service: [fittingspace_llm/README.md](fittingspace_llm/README.md)
- Telemetry pipeline: [azure_functions_telemetry/README.md](azure_functions_telemetry/README.md)

## Local-Only Files

Do not treat these as deployable source of truth:

- `.env`
- `local.settings.json`
- `.venv`, `.venv_local`
- `.pytest_cache/`, `__pycache__/`
- `.tmp_py314_wheels_check/`
- `.data/telemetry.db`
- `fittingspace_llm/result_chat.json`
- `fittingspace_llm/result_style.json`
- runtime artifacts under `deploy_single_min/runtime/`

## Notes

- `deploy_single_min` contains the current user-facing integration demo.
- `fittingspace_llm` is the internal assistant/orchestration service.
- `azure_functions_telemetry` is the event-processing layer for Azure deployment.
