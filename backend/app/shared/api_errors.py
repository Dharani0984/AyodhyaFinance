"""Safe API error envelopes with opt-in local diagnostics."""


def unhandled_error_detail(reference_id, request_path, exc, traceback_text, environment):
    detail = {"message": "The request could not be completed.", "reference_id": reference_id}
    if str(environment or "").strip().lower() in {"dev", "development", "test", "testing"}:
        detail["technical_details"] = {
            "reference_id": reference_id,
            "request_path": request_path,
            "exception_summary": f"{type(exc).__name__}: {exc}",
            "traceback": traceback_text,
        }
    return detail
