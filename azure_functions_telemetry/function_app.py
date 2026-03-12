from __future__ import annotations

import json
import logging

import azure.functions as func
from pydantic import ValidationError

try:
    from shared.blob_metadata import split_binding_name
    from shared.handlers import build_handlers, validation_error_payload
except ImportError:  # pragma: no cover - package import fallback
    from azure_functions_telemetry.shared.blob_metadata import split_binding_name
    from azure_functions_telemetry.shared.handlers import build_handlers, validation_error_payload


app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
logger = logging.getLogger("azure_functions_telemetry")


def _json_response(payload: dict, *, status_code: int) -> func.HttpResponse:
    return func.HttpResponse(
        json.dumps(payload, ensure_ascii=False),
        status_code=status_code,
        mimetype="application/json",
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "content-type, x-api-key",
            "Access-Control-Allow-Methods": "POST, OPTIONS",
        },
    )


@app.function_name(name="CollectUiEvent")
@app.route(route="events/collect", methods=["POST", "OPTIONS"])
def collect_ui_event(req: func.HttpRequest) -> func.HttpResponse:
    if req.method.upper() == "OPTIONS":
        return _json_response({}, status_code=204)

    try:
        body = req.get_json()
    except ValueError:
        return _json_response(
            {"status": "validation_failed", "errors": [{"message": "invalid JSON body"}]},
            status_code=400,
        )

    try:
        result = build_handlers().collect_ui_event(body)
    except ValidationError as exc:
        return _json_response(validation_error_payload(exc), status_code=400)
    except Exception as exc:  # noqa: BLE001
        logger.exception("collect_ui_event_failed")
        return _json_response({"status": "failed", "message": str(exc)}, status_code=500)

    return _json_response(result, status_code=202)


@app.function_name(name="OnModelEventBlobCreated")
@app.blob_trigger(
    arg_name="blob",
    path="%EVENT_LOGS_TRIGGER_PATH%",
    connection="AzureWebJobsStorage",
)
def on_model_event_blob_created(blob: func.InputStream) -> None:
    try:
        result = build_handlers().handle_model_event_blob(blob_name=blob.name, payload=blob.read())
        logger.info("model_event_blob_processed", extra=result)
    except ValidationError as exc:
        logger.error("model_event_blob_validation_failed", extra=validation_error_payload(exc))
    except Exception:
        logger.exception("model_event_blob_failed")


@app.function_name(name="OnStyleUploadBlobCreated")
@app.blob_trigger(
    arg_name="blob",
    path="%STYLE_UPLOADS_TRIGGER_PATH%",
    connection="AzureWebJobsStorage",
)
def on_style_upload_blob_created(blob: func.InputStream) -> None:
    try:
        container_name, blob_name = split_binding_name(blob.name)
        result = build_handlers().handle_style_upload_blob(
            container_name=container_name,
            blob_name=blob_name,
            payload=blob.read(),
        )
        logger.info("style_upload_blob_processed", extra=result)
    except Exception:
        logger.exception("style_upload_blob_failed")


@app.function_name(name="OnTryOnCatvtonResultBlobCreated")
@app.blob_trigger(
    arg_name="blob",
    path="%TRYON_CATVTON_TRIGGER_PATH%",
    connection="AzureWebJobsStorage",
)
def on_tryon_catvton_result_blob_created(blob: func.InputStream) -> None:
    try:
        container_name, blob_name = split_binding_name(blob.name)
        result = build_handlers().handle_tryon_blob(
            container_name=container_name,
            blob_name=blob_name,
            payload=blob.read(),
            stage="catvton",
        )
        logger.info("tryon_catvton_blob_processed", extra=result)
    except Exception:
        logger.exception("tryon_catvton_blob_failed")


@app.function_name(name="OnTryOnQwenResultBlobCreated")
@app.blob_trigger(
    arg_name="blob",
    path="%TRYON_QWEN_TRIGGER_PATH%",
    connection="AzureWebJobsStorage",
)
def on_tryon_qwen_result_blob_created(blob: func.InputStream) -> None:
    try:
        container_name, blob_name = split_binding_name(blob.name)
        result = build_handlers().handle_tryon_blob(
            container_name=container_name,
            blob_name=blob_name,
            payload=blob.read(),
            stage="qwen",
        )
        logger.info("tryon_qwen_blob_processed", extra=result)
    except Exception:
        logger.exception("tryon_qwen_blob_failed")


@app.function_name(name="RunOpsSummary")
@app.schedule(schedule="0 0 * * * *", arg_name="timer", run_on_startup=False, use_monitor=True)
def run_ops_summary(timer: func.TimerRequest) -> None:
    del timer
    try:
        result = build_handlers().run_ops_summary()
        logger.info("ops_summary_completed", extra=result)
    except Exception:
        logger.exception("ops_summary_failed")
