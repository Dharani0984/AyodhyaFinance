"""A retired or unpublished product must not hide history or permit workflow writes."""
import pytest
from fastapi import APIRouter, HTTPException
from sqlalchemy import Column, Integer, JSON, MetaData, String, Table, create_engine, select
from sqlalchemy.pool import StaticPool

import importlib
import importlib.util
from pathlib import Path


def isolated_case_api(monkeypatch):
    # Compose only the legacy handlers in a private module; unrelated routers
    # reflect database tables on import and are tested separately.
    with monkeypatch.context() as patch:
        for module, names in {
            "app.modules.los.public": ("create_application_stage_router", "create_credit_workflow_router",
                "create_allocation_router", "create_post_sanction_router"),
            "app.modules.identity_org.public": ("create_router",),
            "app.modules.los.api.preops": ("create_preops_router",),
            "app.modules.integration_adapter.api.router": ("create_router",),
            "ayodhya.policy_master": ("create_policy_router",),
            "ayodhya.product_masters": ("create_product_master_router",),
            **{f"app.modules.{module}.public": ("create_router",)
                for module in ("masters", "notification", "audit", "product_policy", "documents", "insurance")},
        }.items():
            for name in names:
                patch.setattr(importlib.import_module(module), name, lambda *args: APIRouter())
        for module, name in (
            ("app.modules.identity_org.public", "register_approval_handlers"),
            ("app.modules.audit.public", "subscribe_audit_consumer"),
            ("app.modules.product_policy.public", "subscribe_snapshot_consumer"),
            ("app.modules.los.public", "subscribe_loan_number_consumer"),
            ("app.shared.maker_checker", "register_approval_handler"),
        ):
            patch.setattr(importlib.import_module(module), name, lambda *args: None)
        patch.setattr(importlib.import_module("app.shared.events.bus").event_bus, "subscribe", lambda *args: None)
        path = Path(__file__).resolve().parents[4] / "ayodhya" / "api.py"
        spec = importlib.util.spec_from_file_location("legacy_case_api_test", path)
        api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(api)
        return api


def test_legacy_case_read_only_when_product_unavailable(monkeypatch):
    api = isolated_case_api(monkeypatch)
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    meta = MetaData()
    cases = Table("application_details", meta, Column("id", Integer, primary_key=True),
                  Column("branch_id", Integer), Column("application_number", String),
                  Column("product_code", String), Column("sub_product_code", String),
                  Column("stage", String), Column("status", String), Column("configuration", JSON),
                  Column("product_fields", JSON), Column("requested_amount", Integer))
    Table("credit_workflow_state", meta, Column("application_id", Integer), Column("step_state", JSON))
    Table("loan_numbers", meta, Column("application_id", Integer), Column("loan_number", String), Column("status", String))
    Table("preops_case_state", meta, Column("application_id", Integer))
    Table("application_sections", meta, Column("id", Integer), Column("application_id", Integer),
          Column("section_code", String), Column("payload", JSON))
    history = Table("stage_history", meta, Column("id", Integer), Column("application_id", Integer),
                    *[Column(name, String) for name in ("from_stage", "from_sub_stage", "to_stage",
                      "to_sub_stage", "remarks", "created_at")])
    Table("application_documents", meta, Column("application_id", Integer),
          Column("category", String), Column("review_status", String))
    Table("application_queries", meta, Column("application_id", Integer), Column("status", String))
    meta.create_all(engine)
    with engine.begin() as conn:
        conn.execute(cases.insert().values(id=5, branch_id=2, application_number="APP-DEMO-005",
            product_code="LAP", sub_product_code="STANDARD", requested_amount=500000,
            stage="Pre-Ops", status="Submitted", configuration={"policy_limits_pending": False}, product_fields={}))
        conn.execute(history.insert().values(id=1, application_id=5, from_stage="Application", to_stage="Pre-Ops"))
    def unavailable(*args):
        raise api.ProductUnavailable("not approved")
    def access(user, branch, *args):
        if user != 7 or branch != 2:
            raise HTTPException(403, "Branch denied")
    monkeypatch.setattr(api, "table", lambda service, name: meta.tables[name])
    monkeypatch.setattr(api, "database", lambda service: engine)
    monkeypatch.setattr(api, "case_query", lambda: (select(cases), cases))
    monkeypatch.setattr(api, "branch_access", access)
    monkeypatch.setattr(api, "los_branch_access", access)
    monkeypatch.setattr(api.stage_move, "require_case_visibility", lambda *args: None)
    monkeypatch.setattr(api, "branch_snapshot", lambda *args: {"name": "Branch 2"})
    monkeypatch.setattr(api, "include_customer_names", lambda rows: [dict(row) for row in rows])
    monkeypatch.setattr(api, "get_application_product", unavailable)
    result = api.read_case_detail(2, "APP-DEMO-005", 7)
    assert result["product_configuration_unavailable"]
    assert result["configuration"] == {}
    assert "LAP/STANDARD" in result["product_configuration_message"]
    assert api.case_history(2, "APP-DEMO-005", 7)[0]["to_stage"] == "Pre-Ops"
    for action in (api.case_detail, api.case_readiness, api.case_eligibility, api.submit_case):
        with pytest.raises(HTTPException) as exc:
            action(2, "APP-DEMO-005", 7)
        assert exc.value.status_code == 409
    for action in (api.read_case_detail, api.case_history):
        with pytest.raises(HTTPException) as exc:
            action(1, "APP-DEMO-005", 7)
        assert exc.value.status_code == 403
        with pytest.raises(HTTPException) as exc:
            action(2, "missing", 7)
        assert exc.value.status_code == 404
    # Once the product is genuinely approved, normal detail is restored.
    monkeypatch.setattr(api, "get_application_product", lambda *args: {
        "product_name": "LAP", "configuration": {"policy_limits_pending": False}})
    monkeypatch.setattr(api, "calculate_fee_breakup", lambda *args: None)
    assert not api.read_case_detail(2, "APP-DEMO-005", 7).get("product_configuration_unavailable")
    engine.dispose()


def test_case_register_route_is_registered_once(monkeypatch):
    api = isolated_case_api(monkeypatch)
    routes = [route for route in api.app.routes
              if getattr(route, "path", None) == "/api/branches/{branch}/cases"
              and "GET" in getattr(route, "methods", set())]
    assert len(routes) == 1
    assert routes[0].endpoint is api.list_cases
