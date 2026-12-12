from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.integration_adapter.api import router as mock_router
from app.modules.integration_adapter.api.router import mock_outcome_change_allowed


def client_for(role):
    app = FastAPI()
    app.include_router(mock_router.create_router(lambda: 1, lambda _user: [{"code": role}]))
    return TestClient(app)


def test_mock_outcome_changes_are_testing_only_and_require_mock_mode():
    assert mock_outcome_change_allowed("development", "MOCK")
    assert not mock_outcome_change_allowed("production", "MOCK")
    assert not mock_outcome_change_allowed("uat", "PROD")
    assert not mock_outcome_change_allowed("uat", "UAT")


def test_mock_controls_are_super_admin_only(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    response = client_for("ADMIN").get("/api/integration/mock-control")
    assert response.status_code == 403


def test_production_hides_controls_and_rejects_outcome_changes(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    client = client_for("SUPER_ADMIN")
    read = client.get("/api/integration/mock-control")
    assert read.status_code == 200
    assert read.json() == {"available": False, "reason": "Testing tools are disabled in production", "providers": {}}
    changed = client.put("/api/integration/mock-control/pan", json={"outcome": "success"})
    assert changed.status_code == 409


def test_prod_provider_rejects_mock_outcome_change_before_storage(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "uat")
    monkeypatch.setattr(mock_router, "provider_configuration", lambda _provider: {"mode": "PROD"})
    response = client_for("SUPER_ADMIN").put("/api/integration/mock-control/pan", json={"outcome": "success"})
    assert response.status_code == 409
