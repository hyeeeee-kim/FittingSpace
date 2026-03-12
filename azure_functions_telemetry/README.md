# azure_functions_telemetry

Azure Functions project for telemetry collection, blob-trigger processing, and
operations summary jobs.

## Responsibilities

- Collect browser and BFF telemetry via `POST /api/events/collect`
- Collect sampled realtime frame metrics from `deploy_single_min`
- Read event blobs from `fitting-logs`
- React to style upload and try-on result blobs
- Persist canonical events and blob metadata
- Publish canonical events to Event Hub when configured
- Run hourly anomaly checks and daily summaries

## Directory Layout

```text
azure_functions_telemetry/
  .data/
  README.md
  docs/
    DEPLOYMENT_GUIDE.md
    PROJECT_STRUCTURE.md
  function_app.py
  host.json
  local.settings.json
  local.settings.example.json
  requirements.txt
  __init__.py
  shared/
    config.py
    database.py
    eventhub.py
    handlers.py
    models.py
    webhook.py
  sql/
    001_schema.sql
  stream_analytics/
    stream_metrics_1m.sql
  tests/
    test_handlers.py
  .data/
    telemetry.db
```

## Azure Functions

- `CollectUiEvent`
- `OnModelEventBlobCreated`
- `OnStyleUploadBlobCreated`
- `OnTryOnCatvtonResultBlobCreated`
- `OnTryOnQwenResultBlobCreated`
- `RunOpsSummary`

## Local Run

```powershell
cd C:\Users\NS\FS_integration\azure_functions_telemetry
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item local.settings.example.json local.settings.json
func start --port 7072
```

For local blob triggers you also need Azurite:

```powershell
azurite --location C:\Users\NS\azurite --debug C:\Users\NS\azurite\debug.log
```

## Key Settings

Main environment keys are defined in `shared/config.py`:

- `AzureWebJobsStorage`
- `EVENT_HUB_CONNECTION_STRING`
- `EVENT_HUB_NAME`
- `SQL_BACKEND`
- `SQL_CONNECTION_STRING`
- `OPS_ALERT_WEBHOOK_URL`
- `OPS_TIMEZONE`
- trigger path settings for event logs, style uploads, and try-on outputs

## Data Assets

- SQL schema: [sql/001_schema.sql](sql/001_schema.sql)
- Stream Analytics query: [stream_analytics/stream_metrics_1m.sql](stream_analytics/stream_metrics_1m.sql)
- Structure guide: [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md)
- Deployment guide: [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md)

## Stream Analytics Scope

The Stream Analytics query now covers three output groups from the same Event Hub input:

- Legacy fit-domain rollups into `stream_metrics_1m`
- Assistant operational and orchestration funnel rollups into `assistant_metrics_windowed`
- Realtime sampled frame rollups and anomaly scores into `realtime_metrics_windowed`
  and `realtime_anomaly_windowed`

The 5-minute assistant and realtime rows are defined as 5-minute hopping windows
with a 1-minute hop so they behave as rolling averages in dashboards.

Power BI output is still supported in the query shape here, but Microsoft has
announced retirement of the Azure Stream Analytics Power BI output on October 31,
2027. Keep that in mind if you are creating a new long-lived dashboard path.

## Notes

- Local development defaults to SQLite in `.data/telemetry.db`.
- Azure deployment should use Azure SQL with `SQL_BACKEND=pyodbc`.
- Blob triggers currently use `AzureWebJobsStorage` as their connection source.
