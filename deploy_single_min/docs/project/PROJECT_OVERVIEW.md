# PROJECT_OVERVIEW

## Summary

`deploy_single_min` is the current user-facing application for the
FittingSpace demo. It combines storefront pages, realtime analysis, photo
try-on, and the FitMate assistant BFF into one Flask app.

## Current Scope

- catalog and product detail UI
- FitStream Studio UI
- realtime body, face, and emotion analysis
- Decart session and client token integration
- photo try-on pipeline
- FitMate assistant panel and popup
- assistant chat, recommendation, orchestration, and style review flows
- telemetry forwarding to `azure_functions_telemetry`

## Current Structure

```text
Browser
  -> deploy_single_min
     -> fittingspace_llm
     -> Azure Blob Storage
     -> azure_functions_telemetry
     -> Decart / CatVTON / Qwen
```

## Important Design Points

- `deploy_single_min` is the only public-facing app in this workspace.
- `fittingspace_llm` is treated as an internal service boundary.
- Product mapping is anchored on `runtime/catalog/products.json` and its `code`
  field.
- FitMate responses are reshaped in the BFF so the UI can stay consistent even
  when upstream payloads differ by intent.
- Realtime analysis metrics are sampled and forwarded as telemetry events for
  downstream Stream Analytics aggregation.

## Runtime Footprint

Observed top-level runtime directories:

- `runtime/catalog`
- `runtime/jobs`
- `runtime/logs`
- `runtime/models`
- `runtime/overlays`
- `runtime/realtime`

Some feature-specific directories are created only when those paths are
exercised in local or blob-backed storage mode.

## Main Risks and Constraints

- The Flask app owns several responsibilities at once, so `app.py` is still the
  heaviest integration point.
- Some legacy helper modules remain in the tree even though the active path now
  lives directly in `app.py`.
- Realtime and try-on flows depend on external services or environment-specific
  configuration, so local behavior varies by setup.

## Related Docs

- [../architecture/MODULE_OVERVIEW.md](../architecture/MODULE_OVERVIEW.md)
- [../architecture/SYSTEM_ARCHITECTURE.md](../architecture/SYSTEM_ARCHITECTURE.md)
- [../architecture/INTEGRATION_PIPELINE.md](../architecture/INTEGRATION_PIPELINE.md)
- [../api/API_CONTRACT.md](../api/API_CONTRACT.md)
