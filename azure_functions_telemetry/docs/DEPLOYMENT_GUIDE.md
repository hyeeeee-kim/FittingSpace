# Azure Functions Deployment Guide

This guide is specific to the current `azure_functions_telemetry` project.

## Recommended Hosting Shape

- Azure Functions on Linux
- Python 3.11
- Remote build during publish
- Azure SQL for persistent storage
- Event Hub for streaming output

## Required External Resources

- Storage account used by `AzureWebJobsStorage`
- Event Hub namespace and event hub
- Azure SQL Database
- Optional webhook target for ops alerts

## Important Project-Specific Constraint

All blob triggers in `function_app.py` currently use `AzureWebJobsStorage` as the
binding connection.

That means the following containers must be visible in the same storage account:

- `fitting-logs`
- `aibody-artifacts`
- `catvtonoutput`
- `qwenoutput`

If your runtime writes these blobs to different storage accounts, the current
bindings will not see them.

## Required App Settings

- `AzureWebJobsStorage`
- `EVENT_HUB_CONNECTION_STRING`
- `EVENT_HUB_NAME`
- `SQL_BACKEND=pyodbc`
- `SQL_CONNECTION_STRING`
- `OPS_ALERT_WEBHOOK_URL`
- `OPS_TIMEZONE`
- `EVENT_LOGS_TRIGGER_PATH`
- `STYLE_UPLOADS_TRIGGER_PATH`
- `TRYON_CATVTON_TRIGGER_PATH`
- `TRYON_QWEN_TRIGGER_PATH`

See `shared/config.py` for the complete list.

## Before Publish

1. Run the Azure SQL schema in `sql/001_schema.sql`.
2. Confirm `requirements.txt` is current.
3. Do not publish `local.settings.json` without replacing local-only values.
4. Do not keep `SQL_BACKEND=sqlite` in Azure.
5. Provision Stream Analytics outputs for:
   - `outputSql` -> `stream_metrics_1m`
   - `outputPowerBI` -> legacy fit dashboard dataset
   - `outputAssistantSql` -> `assistant_metrics_windowed`
   - `outputAssistantPowerBI` -> assistant dashboard dataset
   - `outputRealtimeSql` -> `realtime_metrics_windowed`
   - `outputRealtimePowerBI` -> realtime dashboard dataset
   - `outputRealtimeAnomalySql` -> `realtime_anomaly_windowed`
   - `outputRealtimeAnomalyPowerBI` -> anomaly dashboard dataset

## Publish Flow

```powershell
cd C:\Users\NS\FS_integration\azure_functions_telemetry
func azure functionapp publish <FUNCTION_APP_NAME>
```

## Smoke Test

1. Call `POST /api/events/collect`.
2. Confirm a row is written to `raw_events`.
3. Upload a test blob into one watched container.
4. Confirm `blob_assets` and `raw_events` both change.
5. Confirm Event Hub publish succeeds when configured.
6. Submit at least one `/chat`, `/chat/style`, and `/chat/orchestrate` request through
   the app stack and verify `assistant_metrics_windowed` receives both `window_minutes=1`
   and `window_minutes=5` rows.
7. Submit a sampled realtime session and verify `fs.dx.realtime_*` events produce rows in
   `realtime_metrics_windowed` and `realtime_anomaly_windowed`.

## Recommended Follow-Up

- Point `deploy_single_min` at the deployed `/api/events/collect` endpoint
- Connect Azure Stream Analytics to the Event Hub output
- Connect Power BI and Azure SQL to the aggregated metrics tables
- Note that Microsoft has announced retirement of the Azure Stream Analytics
  Power BI output on October 31, 2027
