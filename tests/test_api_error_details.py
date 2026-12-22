from app.shared.api_errors import unhandled_error_detail


def test_unhandled_error_has_sanitized_type_in_development_and_test_only():
    error = RuntimeError("database unavailable")
    detail = unhandled_error_detail("request-123", "/api/los/credit/test", error,
                                    "Traceback (most recent call last):\nRuntimeError", "development")
    assert detail["reference_id"] == "request-123"
    assert detail["technical_details"] == {
        "reference_id": "request-123",
        "exception_summary": "RuntimeError",
    }
    test_detail = unhandled_error_detail("request-456", "/path", error, "trace", "test")
    assert test_detail["technical_details"]["reference_id"] == "request-456"


def test_unhandled_error_never_exposes_technical_details_outside_dev_or_test():
    detail = unhandled_error_detail("request-123", "/api/private", RuntimeError("secret"),
                                    "trace containing secret", "production")
    assert detail == {"message": "The request could not be completed.", "reference_id": "request-123"}


def test_middleware_returns_safe_reference_for_success_and_unhandled_failure(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.shared.api_errors import api_error_boundary

    monkeypatch.setenv("ENVIRONMENT", "development")
    app = FastAPI()
    app.middleware("http")(api_error_boundary)

    @app.get("/success")
    def success():
        return {"ok": True}

    @app.post("/failure")
    def failure():
        raise RuntimeError("password=SECRET")

    client = TestClient(app)
    result = client.get("/success", headers={"X-Request-ID": "valid-reference"})
    assert result.headers["X-Request-ID"] == "valid-reference"
    result = client.post("/failure", headers={"X-Request-ID": "invalid reference"})
    assert result.status_code == 500
    reference = result.headers["X-Request-ID"]
    assert reference != "invalid reference"
    assert result.json()["detail"]["reference_id"] == reference
    assert result.json()["detail"]["technical_details"]["exception_summary"] == "RuntimeError"
    assert "SECRET" not in result.text
