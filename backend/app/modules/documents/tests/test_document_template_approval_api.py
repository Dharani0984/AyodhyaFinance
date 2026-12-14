from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, create_engine
from sqlalchemy.pool import StaticPool

from app.modules.documents.api import router as documents_api


def _client(monkeypatch, *, body="", status="DRAFT", maker_id=11, user_id=12):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata = MetaData()
    templates = Table("documents_template_versions", metadata,
        Column("id", Integer, primary_key=True), Column("maker_id", Integer),
        Column("html_body", String), Column("approval_status", String),
        Column("checker_id", Integer), Column("approved_at", DateTime))
    metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(templates.insert().values(id=1, maker_id=maker_id, html_body=body,
            approval_status=status))
    monkeypatch.setattr(documents_api, "database", lambda _service: engine)
    monkeypatch.setattr(documents_api, "table", lambda _service, _name: templates)
    monkeypatch.setattr(documents_api, "make_event", lambda **_kwargs: None)
    monkeypatch.setattr(documents_api, "publish_event", lambda *_args, **_kwargs: None)
    app = FastAPI()
    app.include_router(documents_api.create_router(
        lambda: user_id, lambda _user: [{"code": "ADMIN"}], lambda *_args: {}))
    return TestClient(app), engine, templates


def test_blank_seed_template_returns_clear_actionable_approval_error(monkeypatch):
    client, _engine, _templates = _client(monkeypatch)

    response = client.post("/api/documents/templates/1/approve")

    assert response.status_code == 422
    assert response.json()["detail"]["message"] == (
        "This draft has no HTML document content. Create a new version, import the approved "
        "legal wording, save it, then ask a different Admin to approve it.")


def test_nonempty_template_can_be_approved_by_a_different_admin(monkeypatch):
    client, engine, templates = _client(monkeypatch, body="<h1>Approved wording</h1>")

    response = client.post("/api/documents/templates/1/approve")

    assert response.status_code == 200, response.text
    assert response.json() == {"id": 1, "approval_status": "APPROVED"}
    with engine.connect() as conn:
        row = conn.execute(templates.select()).mappings().one()
    assert row["approval_status"] == "APPROVED"
    assert row["checker_id"] == 12
    assert row["approved_at"] is not None


def test_already_approved_template_cannot_be_approved_again(monkeypatch):
    client, _engine, _templates = _client(monkeypatch, body="<p>Wording</p>", status="APPROVED")

    response = client.post("/api/documents/templates/1/approve")

    assert response.status_code == 409
    assert response.json()["detail"] == "Only a draft document template can be approved"
