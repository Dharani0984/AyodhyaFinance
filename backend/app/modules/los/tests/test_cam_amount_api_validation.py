from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.los.api.credit_workflow import TermsPreviewInput


def test_terms_preview_returns_field_level_422_for_missing_amount():
    app = FastAPI()
    @app.post("/terms-preview")
    def validate_terms(data: TermsPreviewInput):
        return data.model_dump(mode="json")
    response = TestClient(app).post(
        "/terms-preview",
        json={"amount": None, "tenure_months": 24, "annual_rate_pct": 24},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == "amount"
    assert response.json()["detail"][0]["msg"] == "Value error, Amount is required"


def test_terms_preview_returns_field_level_422_for_empty_amount():
    app = FastAPI()
    @app.post("/terms-preview")
    def validate_terms(data: TermsPreviewInput):
        return data.model_dump(mode="json")
    response = TestClient(app).post(
        "/terms-preview",
        json={"amount": "", "tenure_months": 24, "annual_rate_pct": 24},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == "amount"
    assert response.json()["detail"][0]["msg"] == "Value error, Amount is required"
