"""Safe API error envelopes with opt-in local diagnostics."""
import logging
import os
import re
import uuid

from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


def unhandled_error_detail(reference_id, request_path, exc, traceback_text, environment):
    detail = {"message": "The request could not be completed.", "reference_id": reference_id}
    if str(environment or "").strip().lower() in {"dev", "development", "test", "testing"}:
        detail["technical_details"] = {
            "reference_id": reference_id,
            "exception_summary": type(exc).__name__,
        }
    return detail


async def api_error_boundary(request, call_next, after_response=None):
    request_id = request.headers.get("X-Request-ID", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", request_id):
        request_id = str(uuid.uuid4())
    try:
        response = await call_next(request)
        if after_response:
            try:
                await after_response()
            except Exception:
                logger.exception("Post-response processing failed request_id=%s", request_id)
    except Exception as exc:
        logger.exception("Unhandled API request failure request_id=%s method=%s path=%s",
                         request_id, request.method, request.url.path)
        detail = unhandled_error_detail(request_id, request.url.path, exc, "",
                                        os.getenv("ENVIRONMENT", "production"))
        response = JSONResponse(status_code=500, content={"detail": detail})
    response.headers["X-Request-ID"] = request_id
    return response
