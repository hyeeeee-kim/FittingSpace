# Project Overview: `deploy_single_min`

## Summary

`deploy_single_min` is a single Flask runtime that serves:

- shop catalog UI
- product detail UI
- FitStream realtime studio
- realtime body/face/emotion analysis
- Decart realtime try-on integration
- detail-page photo try-on pipeline using segmentation, CatVTON, and Qwen

There is no database or auth layer. State lives in:

- browser memory
- Flask process memory
- local runtime files and Azure Blob storage

## Entry Point

- backend entry: `run.py`
- Flask app object: `run:app`

Local run on Windows:

```cmd
cd /d C:\Users\withj\Desktop\deploy_single_min
.venv\Scripts\activate.bat
python -m flask --app run:app run --host=127.0.0.1 --port=8000
```

Main UI:

- `http://127.0.0.1:8000/ui/`

## Project Layout

```text
deploy_single_min/
  .env
  requirements.txt
  run.py
  AGENT_HANDOFF.md
  DETAIL_AI_TRYON_INTEGRATION_PLAN.md
  PROJECT_OVERVIEW.md
  mvp_api/
    app.py
    decart_service.py
    photo_tryon_service.py
    pipeline.py
    schemas.py
    settings.py
    storage.py
  runtime/
    catalog/products.json
    jobs/
    logs/
    overlays/
    realtime/
  web/
    index.html
    detail.html
    studio.html
    script.js
    style.css
    app-config.js
```

## Current User Flows

### Catalog and Detail

- `web/index.html` renders the product catalog.
- `web/detail.html` renders one product and the `AI VIRTUAL TRY-ON` panel.
- Product lookup resolves by code, name, or alias.
- Detail image gallery expands from Azure Blob when possible.

### FitStream Studio

- `web/studio.html` is the realtime Decart page.
- `TARGET PRODUCT CODE` applies garment image only.
- `APPLY PROMPT` applies prompt text only.
- `CAPTURE OUTPUT` uploads the current output frame to blob and refreshes the gallery.

### Detail AI Virtual Try-On

- User uploads a person photo.
- Backgrounds load from Azure Blob via `/v1/photo/backgrounds`.
- Step 1: person segmentation
- Step 2: CatVTON fit + background composite
- Step 3: Qwen multi-angle generation
- If Qwen fails, the UI keeps the Step 2 fitted image and shows the Qwen error text.

The detail page includes a custom camera preview canvas that mirrors the Qwen angle UI:

- green handle: azimuth
- pink handle: elevation
- drag interaction supported
- sliders support 1-degree movement

Qwen angle limits:

- azimuth: `0` to `359`
- elevation: `-30` to `60`

## Main APIs

### Product and UI

- `GET /v1/products`
- `GET /v1/products/<query>`
- `GET /v1/products/<query>/reference-image`
- `GET /ui/`
- `GET /ui/<path>`

### Decart

- `POST /v1/decart/session`
- `POST /v1/decart/client-token`

### Detail Photo Try-On

- `GET /v1/photo/backgrounds`
- `GET /v1/photo/backgrounds/files/<filename>`
- `GET /v1/photo/results/<stage>/<filename>`
- `POST /v1/photo/segment`
- `POST /v1/photo/fit`
- `POST /v1/photo/qwen`

### Realtime Analysis

- `POST /v1/realtime/start`
- `POST /v1/realtime/<session_id>/frame`
- `GET /v1/realtime/<session_id>`
- `POST /v1/realtime/<session_id>/stop`

### Captures

- `GET /v1/captures`
- `POST /v1/captures`
- `GET /v1/captures/files/<filename>`

## Storage Model

### Catalog

- primary source: `runtime/catalog/products.json`
- product detail can expand image lists from blob storage
- `reference_image_url` is the garment source of truth

### Runtime Artifacts

- controlled by `STORAGE_BACKEND`
- blob-backed artifacts use `AZURE_BLOB_CONTAINER` + `AZURE_BLOB_PREFIX`

### Capture Images

- upload target: `capture/<generated filename>`
- with current blob setup this is under:
  - `<AZURE_BLOB_CONTAINER>/capture/...`

### Photo Try-On Containers

Photo pipeline settings come from root `.env` only.

Important values:

- `STORAGE_CONNECTION_STRING`
- `INPUT_CONTAINER_NAME`
- `MODEL_CONTAINER_NAME`
- `MODEL_FILE_NAME`
- `SEGMENTATION_CONTAINER_NAME`
- `CATVTON_OUTPUT_CONTAINER_NAME`
- `QWEN_OUTPUT_CONTAINER_NAME`
- `BACKGROUND_CONTAINER_NAME`
- `CATVTON_API_URL`
- `CATVTON_API_KEY`
- `QWEN_SPACE_ID`
- `HF_TOKEN`

## Important Files

### Backend

- `mvp_api/app.py`: main Flask routes and integration glue
- `mvp_api/photo_tryon_service.py`: segmentation, CatVTON, background composite, Qwen
- `mvp_api/decart_service.py`: Decart token/session creation
- `mvp_api/settings.py`: `.env` loading and settings object
- `mvp_api/storage.py`: local/blob storage abstraction

### Frontend

- `web/script.js`: all catalog, detail, studio, capture, and detail try-on logic
- `web/detail.html`: detail page shell and Qwen angle UI
- `web/studio.html`: FitStream realtime page
- `web/style.css`: all styling

## Current Constraints

- `web/script.js` is still monolithic.
- Realtime session state is in memory only.
- Qwen and CatVTON depend on external services and network reachability.
- YOLO cold start can be slow if model is not already present.
- `.env` changes require a server restart.

## Notable Current State

- `azure-photo-web` has been fully removed from the repo.
- Only the integrated code inside `mvp_api/` and `web/` remains.
- Root `.env` is now the only runtime env source.
