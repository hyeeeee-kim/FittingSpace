# Azure Functions Project Structure

This document explains the role of each major directory and file in
`azure_functions_telemetry`.

## Top Level

```text
azure_functions_telemetry/
  .data/
  docs/
  function_app.py
  host.json
  local.settings.json
  local.settings.example.json
  README.md
  requirements.txt
  shared/
  sql/
  stream_analytics/
  tests/
  __init__.py
```

## Files

- `function_app.py`
  - Azure Functions entry point
  - Declares HTTP, blob trigger, and timer trigger functions
- `host.json`
  - Host-level runtime configuration
- `local.settings.example.json`
  - Local development settings template
- `local.settings.json`
  - Local-only settings file created from the template during development
- `README.md`
  - Project overview and startup guide
- `requirements.txt`
  - Python runtime dependencies for the function app
- `__init__.py`
  - Package marker for local imports and tests

## shared/

Reusable application logic behind the trigger bindings.

- `config.py`
  - Environment parsing and runtime settings
- `models.py`
  - Pydantic request and event models
- `handlers.py`
  - Main orchestration layer for event collection, blob processing, and ops summaries
- `database.py`
  - SQLite and Azure SQL persistence layer
- `eventhub.py`
  - Event Hub publishing wrapper
- `webhook.py`
  - Webhook delivery for ops alerts
- `blob_metadata.py`
  - Blob metadata lookup helpers
- `image_utils.py`
  - Image size extraction used by blob-trigger handlers

## sql/

- `001_schema.sql`
  - Azure SQL schema for `raw_events`, `blob_assets`, `stream_metrics_1m`,
    `assistant_metrics_windowed`, `realtime_metrics_windowed`,
    `realtime_anomaly_windowed`, `ops_alert_log`, and `daily_ops_summary`

## stream_analytics/

- `stream_metrics_1m.sql`
  - Azure Stream Analytics query for:
    - legacy fit-domain 1-minute SQL and 5-minute Power BI outputs
    - assistant 1-minute and rolling 5-minute funnel metrics
    - realtime sampled frame 1-minute and rolling 5-minute metrics
    - realtime anomaly scoring on the 1-minute stream

## tests/

- `test_handlers.py`
  - Unit tests covering canonical event handling, blob-trigger paths, and ops summary logic

## Local Runtime Artifacts

- `.data/telemetry.db`
  - SQLite database used only for local development
- `local.settings.json`
  - Local secrets and settings

These files should not be treated as production configuration.
