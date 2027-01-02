"""An authorised lead preview stays readable when the product has no effective version."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, Column, Integer, JSON, MetaData, String, Table
from sqlalchemy.pool import StaticPool

from app.modules.los.api import application_stage as api


def test_missing_product_blocks_conversion_without_hiding_lead(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata = MetaData()
    leads = Table("application_stage_cases", metadata, Column("id", Integer, primary_key=True),
                  Column("branch_id", Integer), Column("product_code", String), Column("sub_product_code", String),
                  Column("step", String), Column("lead_number", String), Column("application_number", String),
                  Column("deleted_at", String))
    master = Table("workflow_master", metadata, Column("id", Integer), Column("configuration", JSON))
    for name in ("sections", "documents", "history", "psr_photos"):
        Table("application_stage_" + name, metadata, Column("case_id", Integer),
              Column("uploaded_at", String), Column("created_at", String))
    metadata.create_all(engine)
    with engine.begin() as db:
        db.execute(leads.insert().values(id=1, branch_id=5, lead_number="LD-BM-HYD-DEMO-001",
                  product_code="PERSONAL_EMPLOYEE", sub_product_code="STANDARD", step="Lead Registration"))
        db.execute(master.insert().values(id=1, configuration={"products": {"PERSONAL_EMPLOYEE": {
            "stages": [{"label": "Application", "steps": [{"label": "Lead Registration",
                        "code": "Lead Registration", "owner_role": "BM"}]}, {"label": "Pre-Ops"}]}}}))

    def unavailable(*args):
        raise api.ProductUnavailable("internal diagnostic")

    monkeypatch.setattr(api, "table", lambda module, name: metadata.tables[name])
    monkeypatch.setattr(api, "database", lambda module: engine)
    monkeypatch.setattr(api, "identify", lambda user, branch: [{"code": "BM"}])
    monkeypatch.setattr(api, "los_role_codes", lambda *_: {"BM"})
    monkeypatch.setattr(api, "has_role", lambda *args: False)
    monkeypatch.setattr(api, "branch_snapshot", lambda user, branch: {"name": "Hyderabad"})
    monkeypatch.setattr(api, "get_application_product", unavailable)
    app = FastAPI()
    app.include_router(api.create_application_stage_router(lambda: 7))
    with TestClient(app) as client:
        path = "/api/los/application/cases/1"
        result = client.get(path)
        assert result.status_code == 200
        assert result.json()["lead_number"] == "LD-BM-HYD-DEMO-001"
        assert not result.json()["application_readiness"]["ready"]
        assert "Masters > Products" in result.json()["conversion_blocker"]
        assert "internal diagnostic" not in result.text
        assert client.post("/api/los/application/leads/1/convert", json={}).status_code == 409
        assert client.get(path).json()["application_number"] is None
        monkeypatch.setattr(api, "branch_snapshot", lambda *args: None)
        assert client.get(path).status_code == 404
    engine.dispose()
