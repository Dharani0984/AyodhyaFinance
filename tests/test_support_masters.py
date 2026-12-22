from datetime import date, datetime
import io
import json

from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import inspect, text

import backend.app  # registers the same app package name used in the runtime
from app.modules.masters.seed import seed
from app.shared.db import database, table


def make_client(tmp_path, monkeypatch):
    masters_url = f"sqlite:///{tmp_path / 'masters.db'}"
    notification_url = f"sqlite:///{tmp_path / 'notification.db'}"
    monkeypatch.setenv("LOS_DATABASE_URL", masters_url)
    monkeypatch.setenv("MASTERS_DATABASE_URL", masters_url)
    monkeypatch.setenv("NOTIFICATION_DATABASE_URL", notification_url)
    monkeypatch.setenv("MASTER_ENCRYPTION_KEY", Fernet.generate_key().decode())
    database.cache_clear()
    table.cache_clear()
    command.upgrade(Config("backend/app/modules/masters/alembic.ini"), "head")
    command.upgrade(Config("backend/app/modules/notification/alembic.ini"), "head")
    from app.modules.masters.api.router import create_router as create_masters_router
    from app.modules.notification.api.router import create_router as create_notification_router
    import app.modules.masters.api.router as master_api
    import app.modules.notification.api.router as notification_api

    monkeypatch.setattr(master_api, "require_master_role", lambda _user, _roles: True)
    monkeypatch.setattr(notification_api, "require_master_role", lambda _user, _roles: True)
    state = {"user": 1}
    app = FastAPI()
    app.include_router(create_masters_router(lambda: state["user"]))
    app.include_router(create_notification_router(lambda: state["user"]))
    return TestClient(app), state, masters_url, notification_url


def test_vendor_bank_data_is_encrypted_and_masked_and_soft_delete(tmp_path, monkeypatch):
    client, _, masters_url, _ = make_client(tmp_path, monkeypatch)
    created = client.post("/api/masters/vendors", json={
        "vendor_type": "VALUER", "name": "Sample Valuer", "contact": {"mobile": "9999999999"},
        "bank_details": {"account_number": "123456789012", "ifsc": "ABCD0001234"},
        "fee_schedule": {"visit": 500}, "status": "ACTIVE",
    })
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["bank_details_masked"]["account_number"] == "********9012"
    assert "bank_details_encrypted" not in payload
    with database("masters").connect() as connection:
        raw = connection.execute(text("select bank_details_encrypted from masters_vendors where id=:id"), {"id": payload["id"]}).scalar_one()
    assert raw != json.dumps({"account_number": "123456789012", "ifsc": "ABCD0001234"})
    listed = client.get("/api/masters/vendors?search=Valuer&page=1&page_size=10")
    assert listed.status_code == 200 and listed.json()["total"] == 1
    deleted = client.delete(f"/api/masters/vendors/{payload['id']}")
    assert deleted.status_code == 200
    assert client.get("/api/masters/vendors").json()["total"] == 0
    with database("masters").connect() as connection:
        assert connection.execute(text("select count(*) from masters_audit_events where entity='vendors'" )).scalar_one() == 2
    database.cache_clear()
    table.cache_clear()


def test_new_tables_use_module_prefixes_and_no_cross_module_foreign_keys(tmp_path, monkeypatch):
    make_client(tmp_path, monkeypatch)
    master_inspector = inspect(database("masters"))
    notification_inspector = inspect(database("notification"))
    master_tables = set(master_inspector.get_table_names())
    notification_tables = set(notification_inspector.get_table_names())
    assert {"masters_vendors", "masters_banks", "masters_pincodes", "masters_holidays", "masters_audit_events"}.issubset(master_tables)
    assert {"notification_templates", "notification_audit_events", "notification_deliveries"}.issubset(notification_tables)
    assert all(not master_inspector.get_foreign_keys(name) for name in master_tables if name.startswith("masters_"))
    assert all(not notification_inspector.get_foreign_keys(name) for name in notification_tables if name.startswith("notification_"))
    database.cache_clear()
    table.cache_clear()


def test_seeded_pincode_lookup_and_excel_dry_run_commit(tmp_path, monkeypatch):
    client, _, _, _ = make_client(tmp_path, monkeypatch)
    seed()
    result = client.get("/api/masters/pincode/500001")
    assert result.status_code == 200
    assert result.json()["state_code"] == "TS"
    assert result.json()["needs_review"] is True

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["pincode", "state", "city", "status"])
    sheet.append(["501101", "Telangana", "Hyderabad", "ACTIVE"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    response = client.post("/api/masters/bulk/pincodes/dry-run",
        files={"file": ("pins.xlsx", buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert response.status_code == 200, response.text
    assert response.json()["valid_rows"] == 1 and response.json()["error_rows"] == 0
    committed = client.post("/api/masters/bulk/pincodes/commit", params={"batch_id": response.json()["batch_id"]})
    assert committed.status_code == 200, committed.text
    assert committed.json()["created"] == 1
    database.cache_clear()
    table.cache_clear()


def test_calendar_helpers_honor_reviewed_working_calendar(tmp_path, monkeypatch):
    client, _, _, _ = make_client(tmp_path, monkeypatch)
    seed()
    weekly = table("masters", "weekly_offs")
    hours = table("masters", "working_hours")
    with database("masters").begin() as connection:
        connection.execute(weekly.update().where(weekly.c.scope == "NATIONAL").values(needs_review=False))
        connection.execute(hours.update().where(hours.c.scope == "NATIONAL").values(needs_review=False))
    from app.modules.masters.public import add_working_hours, is_working_day
    assert is_working_day(date(2026, 12, 11), 1) is True
    assert is_working_day(date(2026, 12, 13), 1) is False
    assert add_working_hours(datetime(2026, 12, 11, 16), 10, 1) == datetime(2026, 12, 14, 17)
    database.cache_clear()
    table.cache_clear()


def test_notification_template_maker_checker_and_versioning(tmp_path, monkeypatch):
    client, actor, _, _ = make_client(tmp_path, monkeypatch)
    body = {"template_code": "LOGIN_OTP", "channel": "SMS", "event_name": "login.otp",
            "language": "English", "variables": ["otp"], "body": "Your code is {otp}",
            "effective_from": "2026-01-01", "metadata": {}}
    created = client.post("/api/notification/templates", json=body)
    assert created.status_code == 201, created.text
    template_id = created.json()["id"]
    assert created.json()["approval_status"] == "DRAFT_PENDING_APPROVAL"
    assert client.post(f"/api/notification/templates/{template_id}/approve", json={}).status_code == 403
    actor["user"] = 2
    approved = client.post(f"/api/notification/templates/{template_id}/approve", json={})
    assert approved.status_code == 200 and approved.json()["approval_status"] == "APPROVED"
    revised_body = dict(body, body="Your updated code is {otp}")
    revised = client.put(f"/api/notification/templates/{template_id}", json=revised_body)
    assert revised.status_code == 200
    assert revised.json()["version"] == 2 and revised.json()["approval_status"] == "DRAFT_PENDING_APPROVAL"
    from app.modules.notification.public import consume_notification_requested
    from app.shared.events.contracts import NotificationRequestedV1
    notification = NotificationRequestedV1(event_id="req-1", event_name="login.otp", channel="SMS",
        language="English", recipient="9999999999", variables={"otp": "2468"})
    first = consume_notification_requested(notification)
    second = consume_notification_requested(notification)
    assert first == second
    deliveries = table("notification", "deliveries")
    with database("notification").connect() as connection:
        delivery = connection.execute(deliveries.select().where(deliveries.c.event_id == "req-1")).mappings().one()
    assert delivery["status"] == "QUEUED_MOCK" and delivery["rendered_content"] == "Your code is [REDACTED]"
    database.cache_clear()
    table.cache_clear()


def test_reference_master_blank_dates_and_partial_ranges(tmp_path, monkeypatch):
    client, _, _, _ = make_client(tmp_path, monkeypatch)
    seed()
    for resource in ("states", "cities", "pincodes", "reason_codes", "vendors", "banks",
                     "lenders", "branch_serviceability", "holidays", "weekly_offs", "working_hours"):
        rows = client.get(f"/api/masters/{resource}").json()["items"]
        if not rows:
            continue
        path = f"/api/masters/{resource}/{rows[0]['id']}"
        saved = client.put(path, json={"effective_from": "", "effective_to": "   "})
        assert saved.status_code == 200, (resource, saved.text)
        assert saved.json()["effective_from"] is None and saved.json()["effective_to"] is None
        assert client.put(path, json={"effective_from": "2026-02-30"}).status_code == 422
        assert client.put(path, json={"effective_from": 20261217}).status_code == 422
        assert client.put(path, json={"effective_from": "2026-01-01", "effective_to": "2026-12-31"}).status_code == 200
        assert client.put(path, json={"effective_to": "2025-12-31"}).status_code == 422
        assert client.get(path).json()["effective_to"] == "2026-12-31"
        assert client.put(path, json={"effective_from": None}).status_code == 200
    state = client.post("/api/masters/states", json={"code": "XX", "name": "Test state",
                         "effective_from": "", "effective_to": ""})
    assert state.status_code == 201, state.text
    assert state.json()["effective_from"] is None
    for key, value in (("holiday_date", ""), ("holiday_date", "  "), ("holiday_date", None)):
        assert client.post("/api/masters/holidays", json={"name": "Test holiday", "scope": "NATIONAL", key: value}).status_code == 422
    holiday = client.post("/api/masters/holidays", json={"name": "Test holiday", "scope": "NATIONAL", "holiday_date": "2026-12-25"})
    assert holiday.status_code == 201, holiday.text
    assert client.put(f"/api/masters/holidays/{holiday.json()['id']}", json={"holiday_date": ""}).status_code == 422
    database.cache_clear()
    table.cache_clear()


def test_record_history_is_filtered_and_contains_masked_before_after(tmp_path, monkeypatch):
    client, actor, _, _ = make_client(tmp_path, monkeypatch)
    created = client.post("/api/masters/vendors", json={
        "name": "Original", "vendor_type": "VALUER",
        "bank_details": {"account_number": "123456789012", "ifsc": "ABCD0001234"},
    })
    assert created.status_code == 201
    record_id = created.json()["id"]
    bank = client.post("/api/masters/banks", json={"name": "Bank", "ifsc_prefix": "ABCD"})
    assert bank.status_code == 201
    actor["user"] = 2
    assert client.put(f"/api/masters/vendors/{record_id}", json={"name": "Updated"}).status_code == 200
    assert client.delete(f"/api/masters/vendors/{record_id}").status_code == 200
    params = {"entity": "vendors", "entity_id": record_id, "page_size": 2}
    response = client.get("/api/masters/audit-events", params=params)
    assert response.status_code == 200
    result = response.json()
    assert result["total"] == 3
    deleted, updated = result["items"]
    assert deleted["action"] == "SOFT_DELETE"
    assert deleted["payload"]["new_value"]["status"] == "INACTIVE"
    assert updated["actor_id"] == 2 and updated["occurred_at"]
    assert updated["payload"]["old_value"]["name"] == "Original"
    assert updated["payload"]["new_value"]["name"] == "Updated"
    assert updated["payload"]["new_value"]["bank_details_masked"]["account_number"] == "********9012"
    assert "123456789012" not in response.text
    assert "bank_details_encrypted" not in response.text
    created = client.get("/api/masters/audit-events", params={**params, "page": 2}).json()["items"][0]
    assert created["action"] == "CREATE"
    assert created["payload"]["old_value"] is None
    assert created["payload"]["new_value"]["name"] == "Original"
    import app.modules.masters.api.router as master_api

    def deny(_user, _roles):
        raise HTTPException(403, "Access denied")

    monkeypatch.setattr(master_api, "require_master_role", deny)
    assert client.get("/api/masters/audit-events", params=params).status_code == 403
    assert client.put(f"/api/masters/vendors/{record_id}", json={"name": "Unauthorized"}).status_code == 403
    database.cache_clear()
    table.cache_clear()


def test_notification_current_revision_history_and_deactivation(tmp_path, monkeypatch):
    client, actor, _, _ = make_client(tmp_path, monkeypatch)
    import app.modules.notification.api.router as api
    from app.modules.notification.public import consume_notification_requested
    from app.shared.events.contracts import NotificationRequestedV1

    def require_role(user, roles):
        if ("ADMIN" if user == 1 else "POLICY_MAKER") not in roles:
            raise HTTPException(403, "Not authorized")
    monkeypatch.setattr(api, "require_master_role", require_role)
    path = "/api/notification/templates"
    data = {"template_code": "CASE_READY", "channel": "SMS", "event_name": "case.ready",
            "language": "English", "variables": ["customer_name"], "body": "Hello {customer_name}",
            "change_reason": "Create message"}
    actor["user"] = 2
    assert client.post(path+"?direct=true", json=data).status_code == 403
    actor["user"] = 1
    assert client.post(path+"?direct=true", json={**data, "body": "{customer_name.__class__}"}).status_code == 422
    first = client.post(path+"?direct=true", json=data)
    assert first.status_code == 201, first.text
    first_id = first.json()["id"]
    assert first.json()["approval_status"] == "APPROVED"

    def queue(event_id, event_name="case.ready"):
        return consume_notification_requested(NotificationRequestedV1(event_id=event_id, event_name=event_name,
            channel="SMS", language="English", recipient="test", variables={"customer_name": "Example"}))
    queue("original")
    changed = {**data, "body": "Ready {customer_name}", "change_reason": "Update message"}
    revised = client.put(f"{path}/{first_id}?direct=true", json=changed)
    assert revised.status_code == 200, revised.text
    second_id = revised.json()["id"]
    assert client.put(f"{path}/{first_id}?direct=true", json=changed).status_code == 409
    assert client.post(path+"?direct=true", json=data).status_code == 409
    queue("revised")
    inactive = client.put(f"{path}/{second_id}?direct=true", json={**changed, "current_status": "INACTIVE"})
    assert inactive.status_code == 200, inactive.text
    queue("disabled")
    rows = client.get(path+"?current_only=true&page_size=1").json()
    assert rows["total"] == 1 and rows["items"][0]["status"] == "INACTIVE"
    history = client.get(path+"/history/CASE_READY").json()["items"]
    assert len(history) == 3 and history[-1]["body"] == data["body"]
    deliveries = table("notification", "deliveries")
    with database("notification").connect() as connection:
        results = {r["event_id"]: r for r in connection.execute(deliveries.select()).mappings()}
        assert results["original"]["template_id"] == first_id
        assert results["original"]["rendered_content"] == "Hello Example"
        assert results["revised"]["rendered_content"] == "Ready Example"
        assert results["disabled"]["status"] == "NO_APPROVED_TEMPLATE"
    database.cache_clear()
    table.cache_clear()
