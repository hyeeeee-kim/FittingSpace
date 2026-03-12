# Power BI Dummy Data

This folder contains generated sample data for Power BI dashboards built on top
of the telemetry pipeline in `azure_functions_telemetry`.

## Files

- `powerbi_dummy/raw_events.csv`: canonical raw event rows
- `powerbi_dummy/raw_events_powerbi.csv`: flattened event fact rows for Power BI
- `powerbi_dummy/blob_assets.csv`: style upload and try-on blob metadata
- `powerbi_dummy/stream_metrics_1m.csv`: 1-minute event-domain rollups
- `powerbi_dummy/assistant_metrics_windowed.csv`: assistant funnel rollups for 1m and 5m windows
- `powerbi_dummy/realtime_metrics_windowed.csv`: realtime frame rollups for 1m and 5m windows
- `powerbi_dummy/realtime_anomaly_windowed.csv`: realtime latency and blur anomalies
- `powerbi_dummy/ops_alert_log.csv`: alert rows for injected incidents
- `powerbi_dummy/daily_ops_summary.csv`: daily summary row
- `powerbi_dummy/manifest.json`: seed, time range, row counts, and incident notes

## Regenerate

```powershell
python azure_functions_telemetry/scripts/generate_powerbi_dummy_data.py
```

## Incident Windows

- style score dip around `2026-03-09T00:40:00Z`
- assistant latency and hybrid failures around `2026-03-09T01:15:00Z`
- realtime frame anomalies around `2026-03-09T02:10:00Z`
