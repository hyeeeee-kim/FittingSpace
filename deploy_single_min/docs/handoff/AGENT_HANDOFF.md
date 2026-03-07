# Agent Handoff: `deploy_single_min`

## 1. What this project is

This repo is a single Flask app that serves:

- catalog UI
- product detail UI
- FitStream realtime Decart UI
- realtime body/face/emotion analysis
- detail-page photo try-on with segmentation, CatVTON, and Qwen
- Azure Blob backed product and capture storage

There is no database and no auth layer.

Runtime state is split across:

- in-memory Flask session/job state
- local runtime files
- Azure Blob containers
- browser-side state for selected product, prompt, Decart session, and detail try-on state

## 2. Entry Point and Run

Entrypoint:

- `run.py` exports `app` from `mvp_api.app`

Local run on Windows:

```cmd
cd /d C:\Users\withj\Desktop\deploy_single_min
.venv\Scripts\activate.bat
python -m flask --app run:app run --host=127.0.0.1 --port=8000
```

Main UI:

- `http://127.0.0.1:8000/ui/`

Important:

- `.env` is loaded in `mvp_api/settings.py` at import time
- root `.env` is the only env source now
- after `.env` changes, restart the Flask server

## 3. Top-Level Structure

```text
deploy_single_min/
  .env
  requirements.txt
  run.py
  PROJECT_OVERVIEW.md
  AGENT_HANDOFF.md
  DETAIL_AI_TRYON_INTEGRATION_PLAN.md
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

## 4. Main User Flows

### Catalog and Detail

- `web/index.html` renders catalog cards.
- `web/detail.html` renders one selected product.
- `/v1/products/<query>` resolves by code, product name, or alias.
- detail gallery can expand beyond static `products.json` by listing product images from blob.

### FitStream Studio

- `web/studio.html` is the main realtime page.
- local camera + analysis are separate from Decart.
- `TARGET PRODUCT CODE` applies garment image only.
- `APPLY PROMPT` applies prompt text only.
- selected product card stays hidden until a product is actually resolved.

### Detail AI Virtual Try-On

- panel lives only on `web/detail.html`
- photo upload is local preview first
- backgrounds load from blob
- pipeline:
  - `POST /v1/photo/segment`
  - `POST /v1/photo/fit`
  - `POST /v1/photo/qwen`
- if Qwen fails, UI keeps the Step 2 CatVTON result visible and shows the raw Qwen error text

### Capture Flow

- `CAPTURE OUTPUT` grabs the current Decart output frame in the browser
- frontend uploads it to `POST /v1/captures`
- backend stores it under `capture/<generated filename>`
- bottom gallery reloads from `GET /v1/captures`

## 5. Frontend File Map

### `web/script.js`

This file owns almost all client behavior:

- catalog load/filter/render
- detail product render
- detail try-on upload/background/step orchestration
- custom Qwen camera preview canvas
- studio initialization
- Decart connect/apply/stop
- capture upload and gallery render

Useful anchors:

- `initializeCatalogPages`
- `initializeStudioPage`
- `connectDecartRealtime`
- `applyTargetProductCode`
- `applyDecartPrompt`
- `runDetailTryOnPipeline`
- `drawDetailCameraCanvas`
- `captureDecartOutput`
- `loadCaptureGallery`

### `web/detail.html`

Important detail-page sections:

- main product image and metadata
- `AI VIRTUAL TRY-ON` panel
- background picker
- preview/output zone
- custom Qwen camera preview canvas
- azimuth/elevation presets
- 1-degree sliders
- generate/save/share buttons

### `web/studio.html`

Main FitStream sections:

- input camera
- Decart output video
- run/capture/stop controls
- profile inputs
- manual prompt input
- target product input
- selected product card
- analysis summary
- capture gallery

### `web/style.css`

All styling lives here.

Recent detail-page additions:

- custom dark camera preview panel
- draggable canvas styling
- preset button states
- responsive detail try-on layout

## 6. Backend File Map

### `mvp_api/app.py`

Main Flask app and integration layer.

Most important routes:

- `GET /health`
- `GET /v1/config`
- `POST /v1/decart/session`
- `POST /v1/decart/client-token`
- `GET /v1/products`
- `GET /v1/products/<product_code>`
- `GET /v1/products/<product_code>/reference-image`
- `GET /v1/photo/backgrounds`
- `GET /v1/photo/backgrounds/files/<filename>`
- `GET /v1/photo/results/<stage>/<filename>`
- `POST /v1/photo/segment`
- `POST /v1/photo/fit`
- `POST /v1/photo/qwen`
- `GET /v1/captures`
- `POST /v1/captures`
- `GET /v1/captures/files/<filename>`
- `POST /v1/realtime/start`
- `POST /v1/realtime/<session_id>/frame`
- `GET /v1/realtime/<session_id>`
- `POST /v1/realtime/<session_id>/stop`
- `GET /ui/`

Important route behavior:

- Qwen limits are enforced server-side:
  - azimuth `0..359`
  - elevation `-30..60`
- product reference image is proxied server-side for reliable same-origin fetch
- capture listing requires blob backend

### `mvp_api/photo_tryon_service.py`

Owns the detail-page photo pipeline:

- background list/download
- segmentation
- CatVTON API call
- CatVTON output + background composite
- Qwen generation
- blob upload/download helpers for photo containers

Important behavior:

- garment input is uploaded into the photo input container as `products/<product_code>/product_01.*`
- Qwen client init uses configurable timeout and retry
- output is written to the Qwen output container and returned as both blob URL and base64 image

### `mvp_api/decart_service.py`

Owns Decart token/session creation.

Current behavior:

- no automatic mock fallback for real failures
- token/session errors surface to the frontend

### `mvp_api/storage.py`

Owns local/blob storage abstraction used by runtime artifacts and capture storage.

## 7. Environment and Storage

### Required root `.env` values

General:

- `DECART_API_KEY`
- `STORAGE_BACKEND`
- `AZURE_BLOB_CONNECTION_STRING`
- `AZURE_BLOB_CONTAINER`
- `AZURE_BLOB_PREFIX`

Photo try-on:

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
- `QWEN_HTTP_TIMEOUT_SEC` or `PHOTO_QWEN_HTTP_TIMEOUT_SEC`
- `QWEN_INIT_RETRIES` or `PHOTO_QWEN_INIT_RETRIES`

### Current storage split

- runtime artifacts: `AZURE_BLOB_CONTAINER/AZURE_BLOB_PREFIX/...`
- studio captures: `AZURE_BLOB_CONTAINER/capture/...`
- detail photo pipeline uses the photo container names from root `.env`

## 8. Product and Catalog Rules

Primary catalog file:

- `runtime/catalog/products.json`

Important rules:

- `reference_image_url` is the garment source of truth
- `reference_image_url` currently points to `product_01.*`
- product query can match code, name, or alias
- detail image gallery prefers full blob folder listing when available

## 9. Current Important UI Rules

### Studio

- garment apply and prompt apply are intentionally separate
- empty selected-product card is hidden
- capture gallery is part of the FitStream page

### Detail Qwen panel

- canvas is draggable
- green handle controls azimuth
- pink handle controls elevation
- sliders move in 1-degree steps
- preset buttons jump to common front/right/back/left and low/eye/high values
- output fallback keeps fitted image when Qwen fails

## 10. Safe Places to Edit

Add or change products:

- `runtime/catalog/products.json`

Change product resolution:

- `mvp_api/app.py`
- `web/script.js`

Change Decart connection behavior:

- `mvp_api/decart_service.py`

Change detail try-on pipeline:

- `mvp_api/photo_tryon_service.py`
- `mvp_api/app.py`
- `web/detail.html`
- `web/script.js`
- `web/style.css`

Change capture behavior:

- `mvp_api/app.py`
- `mvp_api/storage.py`
- `web/script.js`

## 11. Known Watchouts

- `web/script.js` is still monolithic.
- YOLO cold start can be slow.
- Qwen and CatVTON depend on external services.
- in-memory realtime sessions disappear on restart.
- `.venv` is not portable across machines.
- do not reintroduce `azure-photo-web`; it has been fully removed from this repo.

## 12. Quick Smoke Test

Boot:

```cmd
python -m flask --app run:app run --host=127.0.0.1 --port=8000
```

Open:

- `http://127.0.0.1:8000/ui/`

Useful checks:

- `GET /v1/products`
- `GET /v1/products/upper_005`
- `GET /v1/products/옥스포드%20셔츠`
- `GET /v1/products/upper_005/reference-image`
- `GET /v1/photo/backgrounds`
- `GET /v1/captures`
- `POST /v1/decart/client-token`

UI checks:

- product detail opens
- detail camera preview canvas renders
- drag handles update azimuth/elevation
- detail generate runs through Step 1 and Step 2
- Qwen success or fallback message appears correctly
- studio capture uploads and gallery refreshes
