"""Exercise real multipart upload, approval guards and atomic acceptance transition."""
from datetime import date, datetime, timedelta
from hashlib import sha256
from io import BytesIO

from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, MetaData, String, Table, create_engine, select

from app.modules.los.api import post_sanction_workflow as api


def pdf(label):
    buffer = BytesIO()
    canvas = Canvas(buffer)
    canvas.drawString(50, 700, label)
    canvas.save()
    return buffer.getvalue()


def test_manual_signed_copies_and_stage_transition(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'los.sqlite'}")
    meta = MetaData()
    def define(name, **columns):
        return Table(name, meta, *[Column(key, typ, primary_key=key == "id") for key, typ in columns.items()])
    applications = define("application_details", id=Integer, branch_id=Integer, application_number=String)
    requirements = define("loan_requirement", application_id=Integer, product_version_id=Integer, product_fields=JSON)
    summary = define("los_summary", application_id=Integer, stage=String, sub_stage=String, status=String,
                     stage_entered_at=DateTime, assignee_user_id=Integer)
    products = define("product_versions", id=Integer, product_code=String, sub_product_code=String, product_name=String, configuration=JSON)
    define("application_sections", id=Integer, application_id=Integer, section_code=String, payload=JSON)
    master = define("workflow_master", id=Integer, configuration=JSON)
    state = define("post_sanction_workflow_state", application_id=Integer, sanction=JSON, fee_breakup=JSON,
                   step_state=JSON, documents=JSON, tat_due_at=DateTime, tat_breached=Boolean, updated_by=Integer, updated_at=DateTime)
    docs = define("application_documents", id=Integer, application_id=Integer, stage=String, sub_stage=String,
                  category=String, file_name=String, storage_key=String, mime_type=String, size_bytes=Integer,
                  sha256=String, review_status=String, uploaded_by=Integer, uploaded_at=DateTime,
                  reviewed_by=Integer, reviewed_at=DateTime, review_remarks=String)
    history = define("stage_history", id=Integer, application_id=Integer, actor_id=Integer, from_stage=String,
                     to_stage=String, from_sub_stage=String, to_sub_stage=String, from_status=String, to_status=String,
                     remarks=String, elapsed_seconds=Integer, created_at=DateTime)
    allocation = define("allocation_stage_events", id=Integer, event_key=String, application_id=Integer,
                        stage_code=String, source_stage=String, created_at=DateTime, result=String, details=JSON)
    meta.create_all(engine)
    monkeypatch.setattr(api, "database", lambda _: engine)
    monkeypatch.setattr(api, "table", lambda _, name: meta.tables[name])
    monkeypatch.setattr(api, "role_codes", lambda user, *args: {"SANCTION"} if user != 6 else {"OPS"})
    monkeypatch.setattr(api, "branch_access", lambda *args: None)
    monkeypatch.setattr(api, "sanction_permissions", lambda user, *args: {"los.sanction.acceptance": user == 5})
    monkeypatch.setattr(api, "get_application_product", lambda *args: {})
    monkeypatch.setattr(api, "void_expired_sanction_number", lambda *args: None)
    monkeypatch.setattr(api, "publish_audit_event", lambda *args: None)
    monkeypatch.setattr(api, "branch_employees_by_roles", lambda *args: [])
    monkeypatch.setattr(api, "list_workflow_templates", lambda *args: [])
    monkeypatch.setenv("LOS_PRIVATE_DOCUMENT_ROOT", str(tmp_path / "private"))
    monkeypatch.delenv("LOS_S3_BUCKET", raising=False)
    fee = {"total_fees": "100.00", "net_disbursal": "9900.00"}
    monkeypatch.setattr(api, "calculate_fee_breakup", lambda *args: fee)
    flow = {"post_sanction_workflow": {"enabled": True}, "stages": [
        {"label": "Sanction", "steps": [{"label": "Sanction Decision", "owner_role": "SANCTION"},
                                       {"label": "Customer Acceptance", "owner_role": "OPS"}]},
        {"label": "Post-Ops", "steps": [{"label": "Agreement Generation", "owner_role": "POSTOPS"}]}]}
    originals = [pdf("sanction order"), pdf("MITC")]
    manifest = []
    with engine.begin() as c:
        c.execute(applications.insert().values(id=13, branch_id=1, application_number="TEST"))
        c.execute(requirements.insert().values(application_id=13, product_version_id=1, product_fields={"existing":True}))
        c.execute(summary.insert().values(application_id=13, stage="Sanction", sub_stage="Customer Acceptance",
                                         status="In Progress", stage_entered_at=datetime.now(), assignee_user_id=5))
        c.execute(products.insert().values(id=1, product_code="PERSONAL_EMPLOYEE", sub_product_code="STANDARD", product_name="Personal", configuration={}))
        c.execute(master.insert().values(id=1, configuration={"products":{"PERSONAL_EMPLOYEE":flow},
            "allowed_stage_transitions":[{"from":"Sanction","to":"Post-Ops"}]}))
        for i, (content, title) in enumerate(zip(originals, ["Sanction Letter","MITC"]), 1):
            digest = sha256(content).hexdigest()
            key = api.put_private_object(f"tests/original-{i}.pdf", content, "application/pdf")
            c.execute(docs.insert().values(id=i, application_id=13, category="SANCTION_TEMPLATE", stage="Sanction",
                sub_stage="Customer Acceptance", sha256=digest, storage_key=key, review_status="VERIFIED"))
            manifest.append({"id":i, "category":"SANCTION_TEMPLATE", "doc_code":title, "template_version_id":i,
                             "title":title, "language":"English", "sha256":digest})
        sanction = {"approved_at":"test", "valid_until":(date.today()+timedelta(days=1)).isoformat(),
                    "amount":"10000", "tenure_months":12, "annual_interest_rate":"10",
                    "document_mode":"APPROVED_TEMPLATES", "document_language":"English", "document_ids":[1,2],
                    "document_review":{"reviewed_by":5,"documents":{str(d["id"]):d["sha256"] for d in manifest}}}
        c.execute(state.insert().values(application_id=13, sanction=sanction, documents=manifest, fee_breakup=fee,
            step_state={"Customer Acceptance":"In Progress","Agreement Generation":"Pending"}))
    app = FastAPI()
    def actor(x_user: int = Header(5)):
        return x_user
    app.include_router(api.create_post_sanction_router(actor))
    client = TestClient(app)
    base = "/api/los/post-sanction/cases/13"
    def upload(source, content, user=5):
        return client.post(f"{base}/sanction/documents/{source}/signed-copy?document_language=English",
                           files={"file":("signed.pdf",content,"application/pdf")},headers={"X-User":str(user)})
    def accept(verified, user=5):
        return client.post(base+"/acceptance", json={"mode":"SIGNED_COPY","accepted_at":date.today().isoformat()+"T00:00:00",
            "document_language":"English","confirm_manual":True,"verified_signed_documents":verified},headers={"X-User":str(user)})
    execution = {"status":"SIGNING_PENDING","signers":[{"signer_ref_id":"DOC-1-BORROWER",
        "reference_doc_id":"DOC-1","signer_id":"TEST","invitation_link":"https://example.invalid/sign/test"}]}
    with engine.begin() as c:
        c.execute(state.update().values(sanction=dict(sanction, signdesk_execution=execution)))
    link_path = base + "/sanction/signdesk/invitations"
    assert client.get(link_path, headers={"X-User":"7"}).status_code == 403
    links = client.get(link_path)
    assert links.status_code == 200 and links.headers["Cache-Control"] == "no-store"
    assert links.json()["signers"][0]["invitation_link"] == "https://example.invalid/sign/test"
    assert upload(1, pdf("signed")).status_code == 409
    # Restore a separate, not-yet-started manual scenario (fixture only).
    with engine.begin() as c:
        c.execute(state.update().values(sanction=sanction))
    assert upload(1, pdf("signed"), user=6).status_code == 403
    assert upload(1, pdf("signed"), user=7).status_code == 403
    assert upload(1, originals[1]).status_code == 422
    first = upload(1, pdf("first signed")).json()
    assert accept({str(first["id"]):first["sha256"]}).status_code == 422
    second = upload(2, pdf("second signed")).json()
    verified = {str(first["id"]):first["sha256"], str(second["id"]):second["sha256"]}
    replacement = upload(1, pdf("replacement signed")).json()
    assert accept(verified).status_code == 409
    verified = {str(replacement["id"]):replacement["sha256"], str(second["id"]):second["sha256"]}
    assert accept(verified, user=7).status_code == 403
    result = accept(verified)
    assert result.status_code == 200, result.text
    assert result.json()["next_stage"] == "Post-Ops"
    with engine.connect() as c:
        assert c.execute(select(summary.c.stage, summary.c.sub_stage)).one() == ("Post-Ops","Agreement Generation")
        assert c.execute(select(summary.c.assignee_user_id)).scalar_one() is None
        assert c.execute(select(state.c.step_state)).scalar_one()["Customer Acceptance"] == "Completed"
        assert c.execute(select(history.c.to_stage)).scalar_one() == "Post-Ops"
        assert c.execute(select(allocation.c.stage_code)).scalar_one() == "Post-Ops"
        assert c.execute(select(docs.c.review_status).where(docs.c.id == first["id"])).scalar_one() == "REJECTED"
        assert c.execute(select(docs.c.review_status).where(docs.c.id == replacement["id"])).scalar_one() == "VERIFIED"
    assert accept(verified).status_code == 409
