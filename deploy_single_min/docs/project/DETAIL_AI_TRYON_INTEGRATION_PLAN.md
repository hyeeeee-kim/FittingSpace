# Detail AI Try-On Integration Status

## Summary

The detail-page `AI VIRTUAL TRY-ON` integration is now implemented inside the main `deploy_single_min` app.

This file is kept as the current architecture/status note for that work.

## Final Scope

Included:

- keep the main Flask app as the only runtime
- keep `studio.html` and Decart realtime flow separate
- add detail-page-only photo try-on inside `web/detail.html`
- use segmentation, CatVTON, background composite, and Qwen

Explicitly not done:

- no second Flask app
- no second frontend shell
- no separate `azure-photo-web` runtime

## Current Backend State

### Service module

- `mvp_api/photo_tryon_service.py`

Current responsibilities:

- Azure Blob background listing and download
- upload/download helpers for photo pipeline containers
- YOLO segmentation
- CatVTON request orchestration
- CatVTON + selected background composite
- Qwen multi-angle generation

### Routes

- `GET /v1/photo/backgrounds`
- `GET /v1/photo/backgrounds/files/<filename>`
- `GET /v1/photo/results/<stage>/<filename>`
- `POST /v1/photo/segment`
- `POST /v1/photo/fit`
- `POST /v1/photo/qwen`

### Qwen safeguards

Server-side limits:

- azimuth: `0..359`
- elevation: `-30..60`

Client init safeguards:

- configurable timeout
- configurable retry count

Relevant env values:

- `QWEN_HTTP_TIMEOUT_SEC` or `PHOTO_QWEN_HTTP_TIMEOUT_SEC`
- `QWEN_INIT_RETRIES` or `PHOTO_QWEN_INIT_RETRIES`

## Current Frontend State

### Main detail shell

- `web/detail.html`
- `web/script.js`
- `web/style.css`

### Implemented behavior

- upload person image
- load blob backgrounds
- select background
- run segmentation
- run CatVTON fit
- run Qwen angle generation
- preview/save/share result

### Current Qwen angle UI

The detail page now contains a custom camera preview canvas.

Current behavior:

- green handle controls azimuth
- pink handle controls elevation
- drag interaction supported directly on the canvas
- common presets still exist for front/right/back/left and low/eye/high
- sliders support 1-degree movement

### Current fallback behavior

If Step 3 Qwen fails:

- Step 2 fitted image remains visible
- raw Qwen error text is shown below the image
- save/share still work on the available image

## Product and Garment Rules

Product data still comes from the main app:

- `/v1/products`
- `/v1/products/<query>`

Garment input rules:

- selected product resolves by code, name, or alias
- `reference_image_url` is treated as the garment source
- backend proxies the garment image through `/v1/products/<query>/reference-image`
- photo pipeline uploads garment image into:
  - `products/<product_code>/product_01.*`

## Storage Expectations

Root `.env` now owns all required configuration.

Important photo-related keys:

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

Important note:

- `azure-photo-web` has been fully removed
- there is no nested env fallback anymore

## Validation Already Covered

Confirmed during integration:

- Python syntax compile for backend modules
- JS syntax check for `web/script.js`
- background list route shape
- Qwen client initialization
- Qwen Space API metadata fetch
- server-side angle validation responses
- blob-backed product and reference-image routes

## Remaining Operational Risks

- external CatVTON availability
- external Qwen/Hugging Face availability
- YOLO model cold start time
- blob permission or SAS issues for product image expansion

## Practical Edit Map

Change backend photo pipeline:

- `mvp_api/photo_tryon_service.py`
- `mvp_api/app.py`

Change detail try-on UI:

- `web/detail.html`
- `web/script.js`
- `web/style.css`

Change product-to-garment mapping:

- `runtime/catalog/products.json`
- `mvp_api/app.py`

Change timeouts or retries:

- root `.env`
- `mvp_api/settings.py`
- `mvp_api/photo_tryon_service.py`
