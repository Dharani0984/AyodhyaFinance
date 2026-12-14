from app.shared.api_errors import unhandled_error_detail


def test_unhandled_error_has_copyable_traceback_in_development_and_test_only():
    error = RuntimeError("database unavailable")
    detail = unhandled_error_detail("request-123", "/api/los/credit/test", error,
                                    "Traceback (most recent call last):\nRuntimeError", "development")
    assert detail["reference_id"] == "request-123"
    assert detail["technical_details"] == {
        "reference_id": "request-123",
        "request_path": "/api/los/credit/test",
        "exception_summary": "RuntimeError: database unavailable",
        "traceback": "Traceback (most recent call last):\nRuntimeError",
    }
    test_detail = unhandled_error_detail("request-456", "/path", error, "trace", "test")
    assert test_detail["technical_details"]["reference_id"] == "request-456"


def test_unhandled_error_never_exposes_technical_details_outside_dev_or_test():
    detail = unhandled_error_detail("request-123", "/api/private", RuntimeError("secret"),
                                    "trace containing secret", "production")
    assert detail == {"message": "The request could not be completed.", "reference_id": "request-123"}
