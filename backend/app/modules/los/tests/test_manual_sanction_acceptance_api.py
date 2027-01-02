"""Exercise real multipart upload, approval guards and atomic acceptance transition."""
import base64
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from io import BytesIO

import pytest
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    select,
)

from app.modules.los.api import post_sanction_workflow as api


def pdf(label, pages=1):
    buffer = BytesIO()
    canvas = Canvas(buffer)
    for i in range(pages):
        canvas.drawString(50, 700, f"{label} - page {i + 1}")
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


@pytest.mark.parametrize("agreement_mode,scenario,payout_outcome", [
    ("MANUAL","CONSOLIDATED",None), ("MANUAL","CONSOLIDATED_NO_INSURANCE",None),
    ("MANUAL","CONSOLIDATED_SEPARATE",None), ("MANUAL","CONSOLIDATED_FRESH",None), ("MANUAL","AUTO_UPLOAD",None),
    ("MANUAL","AUTO_UPLOAD_BLOCKED",None), ("MANUAL","RESTORE",None),
    ("MOCK","REISSUE",None), ("MANUAL","REISSUE",None),
    ("MANUAL","EXTERNAL","failure"), ("MANUAL","EXTERNAL","pending"),
    ("MANUAL","EXTERNAL","timeout"), ("MOCK","DIGITAL",None),
    ("MOCK","CONFIGURED_MOCK",None), ("MOCK","CONFIGURED_UAT",None),
])
def test_manual_signed_copies_and_stage_transition(monkeypatch, tmp_path, agreement_mode, scenario, payout_outcome):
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
                   step_state=JSON, documents=JSON, agreement=JSON, esign=JSON, enach=JSON, fallback_payment=JSON, postops_maker_id=Integer, qc_maker_id=Integer, qc=JSON, bank_verification=JSON, disbursement_request=JSON, disbursement_approval=JSON, payout=JSON, payout_idempotency_key=String, payout_attempts=Integer, reconciliation_status=String, conditions=JSON, tat_due_at=DateTime, tat_breached=Boolean, updated_by=Integer, updated_at=DateTime)
    docs = define("application_documents", id=Integer, application_id=Integer, stage=String, sub_stage=String,
                  category=String, file_name=String, storage_key=String, mime_type=String, size_bytes=Integer,
                  sha256=String, review_status=String, uploaded_by=Integer, uploaded_at=DateTime,
                  reviewed_by=Integer, reviewed_at=DateTime, review_remarks=String)
    history = define("stage_history", id=Integer, application_id=Integer, actor_id=Integer, from_stage=String,
                     to_stage=String, from_sub_stage=String, to_sub_stage=String, from_status=String, to_status=String,
                     remarks=String, elapsed_seconds=Integer, created_at=DateTime)
    allocation = define("allocation_stage_events", id=Integer, event_key=String, application_id=Integer,
                        stage_code=String, source_stage=String, created_at=DateTime, result=String, details=JSON)
    define("credit_conditions", id=Integer, application_id=Integer, description=String, condition_type=String, status=String)
    queries = define("application_queries", id=Integer, application_id=Integer, status=String)
    allocation_assignments = define("allocation_assignments", id=Integer, application_id=Integer,
        stage_code=String, assigned_user_id=Integer, team_id=Integer, status=String)
    approvals=define("post_sanction_approvals", id=Integer, application_id=Integer, approval_type=String, version=Integer, maker_id=Integer, proposed=JSON, status=String, created_at=DateTime, checker_id=Integer, comment=String, decided_at=DateTime, reason_code=String)
    meta.create_all(engine)
    monkeypatch.setattr(api, "database", lambda _: engine)
    monkeypatch.setattr(api, "table", lambda _, name: meta.tables[name])
    monkeypatch.setattr(api, "role_codes", lambda user, *args: {"POSTOPS"} if user in (8, 9) else {"SANCTION"} if user != 6 else {"OPS"})
    monkeypatch.setattr(api, "los_role_codes", lambda user, *args: {"POSTOPS"} if user in (8, 9) else {"SANCTION"} if user != 6 else {"OPS"})
    monkeypatch.setattr(api, "branch_access", lambda *args: None)
    monkeypatch.setattr(api, "los_branch_access", lambda *args: None)
    monkeypatch.setattr(api, "sanction_permissions", lambda user, *args: {"los.sanction.acceptance": user == 5})
    monkeypatch.setattr(api, "get_application_product", lambda *args: {})
    monkeypatch.setattr(api, "void_expired_sanction_number", lambda *args: None)
    monkeypatch.setattr(api, "publish_audit_event", lambda *args: None)
    monkeypatch.setattr(api, "branch_employees_by_roles", lambda *args: [])
    monkeypatch.setattr(api, "list_workflow_templates", lambda *args: [])
    monkeypatch.setenv("LOS_PRIVATE_DOCUMENT_ROOT", str(tmp_path / "private"))
    monkeypatch.delenv("LOS_S3_BUCKET", raising=False)
    fee = {"total_fees": "100.00", "net_disbursal": "9900.00", "gross_sanctioned_amount":"10000.00"}
    monkeypatch.setattr(api, "calculate_fee_breakup", lambda *args: fee)
    flow = {"post_sanction_workflow": {"enabled": True}, "stages": [
        {"label": "Sanction", "steps": [{"label": "Sanction Decision", "owner_role": "SANCTION"},
                                       {"label": "Customer Acceptance", "owner_role": "OPS"}]},
        {"label": "Post-Ops", "steps": [{"label": label, "owner_role": "POSTOPS"} for label in ("Agreement Generation", "Agreement Verification", "eSign", "eNACH Mandate", "Pre-disbursement Clearance")]},
        {"label": "QC", "steps": [{"label":label,"owner_role":"QC"} for label in ("QC Checklist","QC Approval")]},
        {"label":"Disbursal", "steps":[{"label":label,"owner_role":"DISBURSEMENT"} for label in ("Bank Verification","Disbursement Request","Disbursement Approval","Payout (UTR)")]}]}
    originals = [pdf("sanction order"), pdf("KFS")]
    manifest = []
    with engine.begin() as c:
        c.execute(applications.insert().values(id=13, branch_id=1, application_number="TEST"))
        c.execute(requirements.insert().values(application_id=13, product_version_id=1, product_fields={"existing":True}))
        c.execute(summary.insert().values(application_id=13, stage="Sanction", sub_stage="Customer Acceptance",
                                         status="In Progress", stage_entered_at=datetime.now(), assignee_user_id=5))
        c.execute(products.insert().values(id=1, product_code="PERSONAL_EMPLOYEE", sub_product_code="STANDARD", product_name="Personal", configuration={}))
        c.execute(master.insert().values(id=1, configuration={"products":{"PERSONAL_EMPLOYEE":flow},
            "allowed_stage_transitions":[{"from":"Sanction","to":"Post-Ops"},{"from":"Post-Ops","to":"QC"},{"from":"QC","to":"Post-Ops"},{"from":"QC","to":"Disbursal"}]}))
        for i, (content, title) in enumerate(zip(originals, ["Sanction Letter","KFS"]), 1):
            digest = sha256(content).hexdigest()
            if i == 1:
                monkeypatch.setenv("DOCUMENT_STORAGE_PATH", str(tmp_path / "legacy"))
                key = "13/original.pdf"
                path = tmp_path / "legacy" / key
                path.parent.mkdir(parents=True)
                path.write_bytes(content)
            else:
                key = api.put_private_object(f"tests/original-{i}.pdf", content, "application/pdf")
            category = "SANCTION_ORDER" if i == 1 else "KFS"
            c.execute(docs.insert().values(id=i, application_id=13, category=category, stage="Sanction",
                sub_stage="Customer Acceptance", sha256=digest, storage_key=key, review_status="PENDING" if i == 1 else "VERIFIED"))
            manifest.append({"id":i, "category":category, "doc_code":f"ABFPL/PL/LD-0{i}", "template_version_id":i,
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
    confirmed_manual = []
    def accept(verified, user=5):
        return client.post(base+"/acceptance", json={"mode":"SIGNED_COPY","accepted_at":date.today().isoformat()+"T00:00:00",
            "document_language":"English","confirm_manual":True,"verified_signed_documents":verified,"confirmed_manual_signers":confirmed_manual},headers={"X-User":str(user)})
    def complete_qc_and_payout(los_public):
        headers={"X-User":"5"}
        monkeypatch.setattr(api, "role_codes", lambda user,*args: {"SANCTION","POSTOPS","DISBURSEMENT"} if user==5 else {"QC"} if user in (10,11) else {"DISBURSEMENT","SUPER_ADMIN"} if user==13 else {"DISBURSEMENT"} if user in (12,14) else {"POSTOPS"})
        monkeypatch.setattr(api, "los_role_codes", lambda user,*args: {"SANCTION","POSTOPS","DISBURSEMENT"} if user==5 else {"QC"} if user in (10,11) else {"DISBURSEMENT","SUPER_ADMIN"} if user==13 else {"DISBURSEMENT"} if user in (12,14) else {"POSTOPS"})
        # Independent QC, rework and same-owner return; isolated allocation result is simulated.
        monkeypatch.setattr(api,"list_workflow_templates",lambda kind,*args:[{"code":"TERMS","title":"Terms match"}] if kind=="QC_CHECKLIST" else [])
        monkeypatch.setattr(api,"get_reason_code",lambda *args:{"code":"REWORK"})
        qc_checks={"TERMS":True,"PARTY_borrower_DOCUMENTS":True,"PARTY_borrower_SIGNATURES":True,
            "PARTY_company_SIGNATURES":True}
        if scenario == "EXTERNAL":
            qc_checks.update(PARTY_guarantor_DOCUMENTS=True,PARTY_guarantor_SIGNATURES=True)
        elif scenario == "CONSOLIDATED":
            qc_checks.update({"PARTY_guarantors:G1_DOCUMENTS":True,"PARTY_guarantors:G1_SIGNATURES":True})
            # The consolidated documents must never be independently regenerated in Post-Ops.
            blocked=client.post(base+"/qc/checklist",headers={"X-User":"10"},json={"checks":{},"failed_step":"Agreement Generation","reason_code":"REWORK","remarks":"Document correction"})
            assert blocked.status_code==409 and "signed in Sanction" in blocked.json()["detail"]
        if scenario == "CONSOLIDATED_NO_INSURANCE":
            qc_checks.update({"PARTY_co_applicants:C1_DOCUMENTS":True,"PARTY_co_applicants:C1_SIGNATURES":True,
                              "PARTY_co_applicants:C2_DOCUMENTS":True,"PARTY_co_applicants:C2_SIGNATURES":True})
        rework=client.post(base+"/qc/checklist",headers={"X-User":"10"},json={"checks":{},"failed_step":"Pre-disbursement Clearance","reason_code":"REWORK","remarks":"Review clearance"})
        assert rework.status_code==200,rework.text
        with engine.begin() as c:
            assert c.execute(select(state.c.sanction)).scalar_one()["workflow_owner_id"]==5
            c.execute(summary.update().values(assignee_user_id=5))
        assert client.post(base+"/pre-disbursement-clearance",headers={"X-User":"8"},json={"remarks":"Wrong owner"}).status_code==403
        assert client.post(base+"/pre-disbursement-clearance",headers=headers,json={"remarks":"Rechecked"}).status_code==200
        passed=client.post(base+"/qc/checklist",headers={"X-User":"10"},json={"checks":qc_checks,"remarks":"QC verified"})
        assert passed.status_code==200,passed.text
        assert passed.json()["status"]=="PASSED"
        assert client.post(base+"/qc/approval",headers={"X-User":"10"},json={"remarks":"Same maker"}).status_code==403
        approved=client.post(base+"/qc/approval",headers={"X-User":"11"},json={"remarks":"Independent QC approval"})
        assert approved.status_code==200,approved.text
        with engine.begin() as c:
            c.execute(summary.update().values(assignee_user_id=5))
            c.execute(allocation_assignments.insert().values(application_id=13, stage_code="Disbursal",
                assigned_user_id=5, team_id=2, status="OPEN"))
            flow["post_sanction_workflow"].update(disbursement_payment_mode_policy_key="payment",disbursement_approval_policy_key="authority")
            c.execute(master.update().values(configuration={"products":{"PERSONAL_EMPLOYEE":flow},"allowed_stage_transitions":[]}))
        monkeypatch.setattr(api,"get_application_product",lambda *args:{"policies":{"penny_drop_min_name_match_score":80,"payment":[{"modes":["NEFT"]}],"authority":[{"role":"DISBURSEMENT","max_amount":100000}]}})
        monkeypatch.setattr(api,"is_working_day",lambda *args:True)
        monkeypatch.setattr(api,"branch_snapshot",lambda *args:{"name":"Test Branch"})
        monkeypatch.setattr(api,"allocation_stage_team",lambda stage,**kwargs:{"team_id":2})
        monkeypatch.setattr(api,"allocation_member_available",lambda team,user,**kwargs:team==2 and user==12)
        monkeypatch.setenv("INTEGRATION_PAYOUT_MODE","MOCK")
        monkeypatch.setenv("INTEGRATION_BANK_ACCOUNT_MODE","MOCK")
        bank={"beneficiary_name":"Test Borrower","account_reference":"TEST-ACCOUNT","ifsc":"TEST0000001"}
        assert client.post(base+"/bank-verification",headers={"X-User":"12"},json=bank).status_code==403
        verified_bank=client.post(base+"/bank-verification",headers=headers,json=bank)
        assert verified_bank.status_code==200,verified_bank.text
        proposal={**bank,"amount":"9900.00","payment_mode":"NEFT","disbursement_date":date.today().isoformat(),"remarks":"Test payout"}
        assert client.post(base+"/disbursement-request",headers=headers,json={**proposal,"amount":"10000.00"}).status_code==422
        def request_and_approve():
            out=client.post(base+"/disbursement-request",headers=headers,json=proposal)
            assert out.status_code==200,out.text
            path=base+f"/disbursement-approval/{out.json()['approval_id']}"
            decision={"decision":"APPROVE","comment":"Reviewed"}
            assert client.post(path,headers=headers,json=decision).status_code==403
            assert client.post(path,headers={"X-User":"13"},json=decision).status_code==403
            wrong_team=client.post(path,headers={"X-User":"14"},json=decision)
            assert wrong_team.status_code==403 and "approved Disbursal team" in wrong_team.json()["detail"]
            with monkeypatch.context() as patch:
                patch.setattr(api, "allocation_stage_team", lambda *args,**kwargs:None)
                missing_team=client.post(path,headers={"X-User":"12"},json=decision)
            assert missing_team.status_code==409 and "Configure" in missing_team.json()["detail"]
            with monkeypatch.context() as patch:
                patch.setattr(api, "allocation_stage_team", lambda *args,**kwargs:{"team_id":9})
                changed_team=client.post(path,headers={"X-User":"12"},json=decision)
            assert changed_team.status_code==409 and "Restore" in changed_team.json()["detail"]
            approved=client.post(path,headers={"X-User":"12"},json=decision)
            assert approved.status_code==200,approved.text
            return out.json()["request"]["idempotency_key"]
        payout_context = dict(context) if scenario.startswith("CONSOLIDATED") else {}
        payout_context.update(schedule={"schedule":[{"payment":"879.16"}],"emi":"879.16"},
                              signers=[{"role":"borrower","name":"Test Borrower"}])
        monkeypatch.setattr(los_public,"load_document_context",lambda *args:payout_context)
        event_calls=[]
        monkeypatch.setattr(api.event_bus,"publish",lambda name,version,payload:event_calls.append((name,payload.model_dump())))
        with engine.begin() as c:
            c.execute(products.update().values(configuration={"integration_mock":{"payout":payout_outcome or "failure"}}))
        first_key=request_and_approve()
        with engine.begin() as c:
            c.execute(queries.insert().values(application_id=13,status="RESPONDED"))
        with monkeypatch.context() as patch:
            patch.setattr(api, "submit_payout", lambda *a, **kw: pytest.fail("Payout adapter called with an outstanding query"))
            blocked=client.post(base+"/payout",headers=headers,json={"remarks":"Blocked payout"})
        assert blocked.status_code==409 and "Query tab" in blocked.json()["detail"]
        with engine.begin() as c:
            assert c.execute(select(state.c.payout_attempts)).scalar_one() in (0, None)
            assert c.execute(select(summary.c.sub_stage)).scalar_one()=="Payout (UTR)"
            c.execute(queries.update().values(status="CLEARED"))
        if scenario.startswith("CONSOLIDATED"):
            # QC approval snapshots alone cannot prove the original and signed
            # files still exist. Rejected evidence must block actual payout.
            with engine.begin() as c:
                saved_sanction=c.execute(select(state.c.sanction)).scalar_one()
                signed_id=saved_sanction["customer_acceptance"]["signed_documents"][0]["id"]
                c.execute(docs.update().where(docs.c.id==signed_id).values(review_status="REJECTED"))
            with monkeypatch.context() as patch:
                patch.setattr(api, "submit_payout", lambda *a, **kw: pytest.fail("Payout adapter called with rejected signed evidence"))
                invalid=client.post(base+"/payout",headers=headers,json={"remarks":"Invalid signed evidence"})
            assert invalid.status_code==409 and "signed consolidated PDF" in invalid.json()["detail"]
            with engine.begin() as c:
                assert c.execute(select(state.c.payout_attempts)).scalar_one() in (0,None)
                c.execute(docs.update().where(docs.c.id==signed_id).values(review_status="VERIFIED"))
                signed_key=c.execute(select(docs.c.storage_key).where(docs.c.id==signed_id)).scalar_one()
            read_document=api.get_application_document
            def missing_signed_file(key):
                if key==signed_key:
                    raise FileNotFoundError("Fixture storage missing")
                return read_document(key)
            with monkeypatch.context() as patch:
                patch.setattr(api, "get_application_document", missing_signed_file)
                patch.setattr(api, "submit_payout", lambda *a, **kw: pytest.fail("Payout adapter called with unavailable signed file"))
                invalid=client.post(base+"/payout",headers=headers,json={"remarks":"Missing signed file"})
            assert invalid.status_code==409 and "signed consolidated PDF is unavailable" in invalid.json()["detail"]
            assert not event_calls

        failure=client.post(base+"/payout",headers=headers,json={"remarks":"Test outcome"})
        assert failure.status_code==200,failure.text
        if payout_outcome in ("pending", "timeout"):
            original = failure.json()
            assert original["status"] == payout_outcome.upper()
            assert original["idempotency_key"] == first_key
            assert original["utr"] is None
            assert original["reconciliation_status"] == "PENDING_RECONCILIATION"
            assert event_calls == []
            # A later mock success must not trigger a second transfer or let a
            # new maker/checker request replace the uncertain transaction.
            with engine.begin() as c:
                c.execute(products.update().values(configuration={"integration_mock":{"payout":"success"}}))
            with monkeypatch.context() as patch:
                patch.setattr(api, "submit_payout", lambda *a, **kw: pytest.fail("Uncertain payout was submitted again"))
                replay = client.post(base+"/payout",headers=headers,json={"remarks":"Repeat uncertain result"})
                assert replay.status_code == 200, replay.text
                assert replay.json()["replayed"] is True
                assert replay.json()["status"] == original["status"]
                assert replay.json()["idempotency_key"] == first_key
                assert replay.json()["utr"] is None
                assert client.post(base+"/disbursement-request",headers=headers,json=proposal).status_code == 409
                assert client.post(base+"/payout/outputs",headers=headers,json={}).status_code == 409
            assert event_calls == []
            with engine.connect() as c:
                saved = c.execute(select(state.c.payout,state.c.payout_attempts,
                    state.c.payout_idempotency_key,state.c.reconciliation_status)).mappings().one()
                assert saved["payout_attempts"] == 1
                assert saved["payout_idempotency_key"] == first_key
                assert saved["payout"]["status"] == original["status"]
                assert saved["reconciliation_status"] == "PENDING_RECONCILIATION"
                assert c.execute(select(summary.c.sub_stage)).scalar_one() == "Payout (UTR)"
                assert c.execute(select(summary.c.status)).scalar_one() != "Completed"
            return
        assert failure.json()["status"]=="FAILURE"
        with engine.begin() as c:
            c.execute(products.update().values(configuration={"integration_mock":{"payout":"success"}}))
        second_key=request_and_approve()
        assert first_key!=second_key
        if scenario.startswith("CONSOLIDATED"):
            # Actual post-disbursal renderer must fail safely until approved
            # unsigned output formats are installed, even after mock payout.
            post_configs = define("workflow_configurations", id=Integer, version=Integer, product_code=String,
                                  sub_product_code=String, language=String, approval_status=String, rules=JSON)
            post_templates = define("template_versions", id=Integer, doc_code=String, title=String,
                                    approval_status=String, product_code=String, language=String,
                                    stage=String, html_body=String)
            post_configs.create(engine)
            post_templates.create(engine)
        else:
            def no_template(*args):
                raise ValueError("Approved welcome template is missing.")
            monkeypatch.setattr(api,"render_post_disbursal",no_template)
        success=client.post(base+"/payout",headers=headers,json={"remarks":"Test retry"})
        assert success.status_code==200,success.text
        paid=success.json()
        assert paid["status"]=="SUCCESS" and paid["document_status"]=="PENDING"
        assert len(event_calls)==2
        assert event_calls[1][1]["mandate"]["umrn"] is None and event_calls[1][1]["parties"][0]["role"]=="borrower"
        if scenario.startswith("CONSOLIDATED"):
            # The payout context above deliberately returns a different, partial schedule
            # and legacy-only party list. The signed pack is the authoritative snapshot.
            assert paid["final_schedule"] == schedule
            assert event_calls[1][1]["repayment_schedule"] == schedule["schedule"]
            expected = ["borrower"] + (["guarantors:G1"] if scenario == "CONSOLIDATED" else
                        ["co_applicants:C1", "co_applicants:C2"] if scenario == "CONSOLIDATED_NO_INSURANCE" else [])
            assert [party["party_key"] for party in event_calls[1][1]["parties"]] == expected
        replay=client.post(base+"/payout",headers=headers,json={"remarks":"Repeat"})
        assert replay.json()["utr"]==paid["utr"] and replay.json()["replayed"] is True
        monkeypatch.setattr(api,"submit_payout",lambda *args,**kw:pytest.fail("Output retry called payout adapter"))
        if scenario.startswith("CONSOLIDATED"):
            from app.modules.documents.services.workflow_configuration import (
                DocumentRule,
            )
            rows = [{"id":21,"doc_code":"WELCOME","title":"Welcome","html_body":"<p>SYNTHETIC WELCOME {{disbursement.utr}}</p>"},
                    {"id":22,"doc_code":"SCHEDULE","title":"Schedule","html_body":"<p>SYNTHETIC SCHEDULE</p>{{schedule.repayment_table}}"}]
            with engine.begin() as c:
                c.execute(post_templates.insert(), [dict(row,approval_status="APPROVED",product_code="PERSONAL_EMPLOYEE",
                    language="EN",stage="POST_DISBURSAL") for row in rows])
                c.execute(post_configs.insert().values(id=9,version=1,product_code="PERSONAL_EMPLOYEE",
                    sub_product_code="STANDARD",language="EN",approval_status="APPROVED",rules=[
                        DocumentRule(template_id=row["id"],name=row["title"],generation_stage="POST_DISBURSAL",
                            verification_stage="POST_DISBURSAL",order=idx).model_dump()
                        for idx,row in enumerate(rows,1)]))
        else:
            monkeypatch.setattr(api,"render_post_disbursal",lambda *args:[
                ({"id":21,"doc_code":"WELCOME","title":"Welcome","workflow_configuration_id":9,"workflow_configuration_version":1},pdf("Welcome")),
                ({"id":22,"doc_code":"SCHEDULE","title":"Schedule","workflow_configuration_id":9,"workflow_configuration_version":1},pdf("Schedule"))])
        output=client.post(base+"/payout/outputs",headers=headers,json={})
        assert output.status_code==200,output.text
        assert len(output.json().get("post_documents", []))==2, output.text
        assert len(event_calls)==3
        if scenario.startswith("CONSOLIDATED"):
            assert event_calls[2][1]["parties"] == event_calls[1][1]["parties"]
            for doc in output.json()["post_documents"]:
                assert doc["signing_method"] == "NONE"
                with engine.connect() as conn:
                    key = conn.execute(select(docs.c.storage_key).where(docs.c.id==doc["id"])).scalar_one()
                content = api.get_application_document(key)[0]
                assert sha256(content).hexdigest() == doc["sha256"]
                pdf_text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(content)).pages)
                assert (paid["utr"] if doc["doc_code"]=="WELCOME" else "Closing principal") in pdf_text
        again=client.post(base+"/payout/outputs",headers=headers,json={})
        assert again.json()["post_documents"]==output.json()["post_documents"]
        assert len(event_calls)==3
        with engine.connect() as c:
            assert c.execute(select(state.c.payout_attempts)).scalar_one()==2
            assert c.execute(select(summary.c.status)).scalar_one()=="Completed"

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
    if scenario.startswith("CONSOLIDATED"):
        from app.modules.documents import public as documents_public
        from app.modules.documents.services.consolidated_sanction import (
            AGREEMENT_CODES,
            INSURANCE_CODE,
        )
        from app.modules.insurance import public as insurance_public
        from app.modules.los import public as los_public

        election = {"id": 9, "election": "OPT_OUT" if scenario == "CONSOLIDATED_NO_INSURANCE" else "OPT_IN"}
        monkeypatch.setattr(insurance_public, "get_application_election", lambda *_: election)
        from app.modules.documents.services import fixed_sanction_formats
        from app.modules.documents.services.consolidated_sanction import GUARANTEE_CODE
        from app.modules.product_policy.services.policy_engine import (
            calculate_emi_schedule,
        )
        from app.shared import db as shared_db

        schedule = calculate_emi_schedule("10000", "10", 12, apr_initial_amount="9900")
        schedule["tenure_months"] = 12
        schedule["total_repayment"] = str(sum(Decimal(row["payment"]) for row in schedule["schedule"]))
        fresh_case = scenario == "CONSOLIDATED_FRESH"
        if fresh_case:
            # Reset only this isolated synthetic fixture to Credit-approved /
            # Sanction Decision. Exercise the real maker/checker endpoints.
            credit = define("credit_decisions", id=Integer, application_id=Integer, decision_type=String,
                            decision=String, status=String, version=Integer, payload=JSON)
            credit.create(engine)
            flow["post_sanction_workflow"]["sanction_validity_policy_key"] = "validity_days"
            with engine.begin() as c:
                c.execute(credit.insert().values(id=1,application_id=13,decision_type="FINAL_CREDIT_APPROVAL",
                    decision="APPROVE",status="APPROVED",version=1,payload={"approved_amount":"10000",
                    "approved_tenure_months":12,"annual_rate_pct":"10","conditions":[]}))
                c.execute(state.update().values(sanction=None,fee_breakup=None,documents=[],
                    step_state={"Sanction Decision":"In Progress","Customer Acceptance":"Pending"}))
                c.execute(summary.update().values(sub_stage="Sanction Decision"))
                c.execute(master.update().values(configuration={"products":{"PERSONAL_EMPLOYEE":flow},
                    "allowed_stage_transitions":[{"from":"Sanction","to":"Post-Ops"},{"from":"Post-Ops","to":"QC"},
                    {"from":"QC","to":"Post-Ops"},{"from":"QC","to":"Disbursal"}]}))
            monkeypatch.setattr(api,"get_application_product",lambda *args:{"policies":{"validity_days":30}})
            monkeypatch.setattr(api,"calculate_schedule",lambda *args,**kwargs:schedule)
            monkeypatch.setattr(api,"sanction_permissions",lambda user,*args:{
                "los.sanction.submit":user==5,"los.sanction.approve":user in (5,7),
                "los.sanction.acceptance":user==5})
            submitted = client.post(base+"/sanction",json={"remarks":"Test maker"})
            assert submitted.status_code==200 and submitted.json()["status"]=="PENDING_CHECKER",submitted.text
            decision_path = base+f"/sanction/{submitted.json()['approval_id']}/decision"
            decision_body = {"decision":"APPROVE","comment":"Test checker"}
            assert client.post(decision_path,json=decision_body).status_code==403
            approved = client.post(decision_path,json=decision_body,headers={"X-User":"7"})
            assert approved.status_code==200,approved.text
            assert approved.json()["sanction"]["schedule"]==schedule
            with engine.connect() as c:
                assert c.execute(select(summary.c.sub_stage)).scalar_one()=="Customer Acceptance"
                assert c.execute(select(requirements.c.product_fields)).scalar_one()["sanction_fee_breakup"]==fee
        else:
            with engine.begin() as c:
                sanction["schedule"] = schedule
                c.execute(state.update().values(sanction=sanction))
        revision = [0]
        monkeypatch.setattr(los_public, "current_revision", lambda *_: revision[0])
        separate = scenario == "CONSOLIDATED_SEPARATE"
        include_insurance = scenario != "CONSOLIDATED_NO_INSURANCE"
        guarantors = [{"party_id":"G1","full_name":"Test Guarantor"}] if scenario == "CONSOLIDATED" else []
        co_applicants = [{"party_id":"C1","full_name":"Test Co One"},
                         {"party_id":"C2","full_name":"Test Co Two"}] if not include_insurance else []
        identity = {"full_name":"Test Borrower","pan":"TESTP1234X","current_address":"Synthetic test address"}
        context = {"application":{"id":13,"application_number":"TEST",**identity}, "kyc":identity,
            "approved_credit":{"amount":"10000","annual_interest_rate":"10","tenure_months":12,"emi":schedule["emi"]},
            "locked_fee_breakup":fee,"approved_fee_breakup":fee,"fee_breakup_locked":True,
            "product_code":"PERSONAL_EMPLOYEE","product":{"rate_min_pa":"8","rate_max_pa":"24"},
            "insurance_offered":True,"insurance_election":election["election"],"insurance_election_id":9,
            "guarantors":guarantors,"co_applicants":co_applicants,"guarantor_required":bool(guarantors),
            "signers":[{"role":"company","name":"Test Officer"}],"execution_state":"TS",
            "schedule":schedule,"template_values":{"borrower":identity,"schedule":schedule}}
        def load_context(*args):
            return dict(context, source_hashes={"case_data_revision":revision[0]})
        monkeypatch.setattr(los_public, "load_document_context", load_context)
        # Only test-local temporary files are marked approved; no release assets
        # are installed in the application or used against real cases.
        format_root = tmp_path / "synthetic-test-release"
        directory = format_root / "EN"
        directory.mkdir(parents=True)
        entries = []
        for index, code in enumerate((*AGREEMENT_CODES, GUARANTEE_CODE, INSURANCE_CODE)):
            filename = f"section-{index}.html"
            body = f"<h2>SYNTHETIC TEST ONLY {code}</h2>"
            body += "<p>{{guarantor.full_name}}</p>" if code == GUARANTEE_CODE else "<p>{{borrower.full_name}}</p>"
            if code.endswith("LD-14"):
                body += "{{schedule.repayment_table}}"
            content = body.encode()
            (directory / filename).write_bytes(content)
            entries.append({"code":code,"file":filename,"sha256":sha256(content).hexdigest(),"title":code,
                            "required_fields":[],"insurer_replica_approved":code == INSURANCE_CODE})
        (directory / "manifest.json").write_text(json.dumps({"version":1,"approval_reference":"SYNTHETIC TEST ONLY",
            "sections":entries}),encoding="utf-8")
        monkeypatch.setattr(fixed_sanction_formats,"FORMAT_ROOT",format_root)
        collected = define("application_template_values", application_id=Integer, source=String, values_json=JSON)
        collected.create(engine)
        monkeypatch.setattr(shared_db,"database",lambda service: engine)
        monkeypatch.setattr(shared_db,"table",lambda service,name: meta.tables[name])
        monkeypatch.setattr(documents_public,"_active_approved_stamp_rule",lambda *args:
            {"id":1,"version":1,"rule_json":{"calculation":"FLAT","amount":"50"},"cap_amount":None})
        path = base + "/sanction/documents/consolidated-issue"
        request_data = {"document_language":"English", "separate_kfs":separate,
                        "reissue_reason":"Switch to approved consolidated originals"}
        assert client.post(path, json=request_data, headers={"X-User":"7"}).status_code == 403
        if not fresh_case:
            assert client.post(path, json={"document_language":"English"}).status_code == 409
        else:
            request_data.pop("reissue_reason")
        readiness_path = base + "/sanction/documents/consolidated-readiness"
        params = {"document_language":"English","separate_kfs":separate}
        if scenario == "CONSOLIDATED":
            with monkeypatch.context() as patch:
                patch.setattr(fixed_sanction_formats,"FORMAT_ROOT",tmp_path/"not-installed")
                unavailable = client.get(readiness_path,params=params).json()
                assert not unavailable["execution_enabled"] and "not installed" in unavailable["message"]
                assert client.post(path,json=request_data).status_code == 422
            good_values = context["template_values"]
            context["template_values"] = dict(good_values, borrower={})
            missing = client.get(readiness_path,params=params).json()
            assert not missing["execution_enabled"] and "borrower.full_name" in missing["message"]
            assert client.post(path,json=request_data).status_code == 422
            context["template_values"] = good_values
            with engine.connect() as c:
                assert len(c.execute(select(docs)).all()) == 2
        ready = client.get(readiness_path,params=params)
        assert ready.status_code == 200 and ready.json()["execution_enabled"], ready.text
        with engine.begin() as c:
            c.execute(queries.insert().values(application_id=13,status="OPEN"))
        blocked = client.get(readiness_path,params=params).json()
        assert not blocked["execution_enabled"] and any("Query tab" in item for item in blocked["execution_blockers"])
        with engine.begin() as c:
            c.execute(queries.delete())
        context["schedule"] = dict(schedule, apr_pct=30)
        stale = client.get(readiness_path,params=params).json()
        assert not stale["execution_enabled"] and any("re-approval" in item for item in stale["execution_blockers"])
        assert client.post(path,json=request_data).status_code == 422
        context["schedule"] = schedule
        preview = client.get(base+"/sanction/documents/consolidated-preview",params=dict(params,slot="agreement"))
        assert preview.status_code == 200 and preview.json()["review_only"], preview.text
        preview_pdf = PdfReader(BytesIO(base64.b64decode(preview.json()["pdf_base64"])))
        assert all("REVIEW ONLY" in page.extract_text() for page in preview_pdf.pages)
        assert any("Closing principal" in page.extract_text() for page in preview_pdf.pages)
        result = client.post(path, json=request_data)
        assert result.status_code == 200, result.text
        generated = result.json()["documents"]
        assert len(generated) == 1 + include_insurance + separate
        assert all(item["signing_method"] == "MANUAL" for item in generated)
        assert generated[0]["page_count"] >= 5
        assert generated[0]["sha256"] != preview.json()["sha256"]
        with engine.connect() as connection:
            original_key = connection.execute(select(docs.c.storage_key).where(docs.c.id==generated[0]["id"])).scalar_one()
        original_pdf = PdfReader(BytesIO(api.get_application_document(original_key)[0]))
        assert all("REVIEW ONLY" not in page.extract_text() for page in original_pdf.pages)
        assert any("Closing principal" in page.extract_text() for page in original_pdf.pages)
        assert client.post(path, json={"document_language":"English","separate_kfs":separate}).json()["status"] == "ALREADY_ISSUED"
        election["id"] = 10
        assert client.post(path, json={"document_language":"English","separate_kfs":separate}).status_code == 409
        election["id"] = 9
        assert client.post(base+"/sanction/documents/generate", json={"document_language":"English"}).status_code == 409
        assert client.post(base+"/sanction/documents/review", json={"documents":
            {str(doc["id"]):doc["sha256"] for doc in generated}, "remarks":"Reviewed approved terms"}).status_code == 200
        assert client.post(base+"/acceptance", json={"mode":"ESIGN","accepted_at":date.today().isoformat()+"T00:00:00",
            "document_language":"English","confirm_mock":True}).status_code == 409
        def confirmed_upload(doc, reference=None, content=None):
            form = {"confirm_upload":"true","original_sha256":doc["sha256"]}
            if reference:
                form["stamp_reference"] = reference
            return client.post(base+f"/sanction/documents/{doc['id']}/signed-copy?document_language=English",
                data=form, files={"file":("signed.pdf",content or pdf("Signed "+doc["slot"], doc["page_count"]),"application/pdf")})
        assert confirmed_upload(generated[0]).status_code == 422
        assert confirmed_upload(generated[0], "TEST-STAMP", pdf("Missing pages")).status_code == 422
        additional_rows = 0
        additional_issues = 0
        if scenario == "CONSOLIDATED":
            # A data correction makes the active issue outdated even before acceptance.
            old_signed = pdf("Old physical agreement", generated[0]["page_count"])
            uploaded = confirmed_upload(generated[0], "TEST-STAMP", old_signed)
            assert uploaded.status_code == 200, uploaded.text
            old_signed_id = uploaded.json()["id"]
            revision[0] = 1
            assert confirmed_upload(generated[1]).status_code == 409
            assert client.post(base+"/sanction/documents/review", json={"documents":
                {str(doc["id"]):doc["sha256"] for doc in generated}, "remarks":"Reviewed stale issue"}).status_code == 409
            fresh = client.post(path, json={"document_language":"English","separate_kfs":False,
                                            "reissue_reason":"Regenerate after approved case data change"})
            assert fresh.status_code == 200, fresh.text
            old_docs, generated = generated, fresh.json()["documents"]
            assert not {doc["id"] for doc in old_docs}.intersection(doc["id"] for doc in generated)
            with engine.connect() as c:
                assert c.execute(select(docs.c.review_status).where(docs.c.id==old_signed_id)).scalar_one() == "REJECTED"
                assert c.execute(select(docs.c.id).where(docs.c.id==old_docs[0]["id"])).scalar_one() == old_docs[0]["id"]
            assert client.post(base+"/sanction/documents/review", json={"documents":
                {str(doc["id"]):doc["sha256"] for doc in generated}, "remarks":"Reviewed fresh issue"}).status_code == 200
            assert confirmed_upload(generated[0], "TEST-STAMP", old_signed).status_code == 422
            # The old signed row is also rejected if a correction cleared the issue history.
            with engine.begin() as c:
                saved = c.execute(select(state.c.sanction)).scalar_one()
                history = saved.pop("document_issue_history")
                c.execute(state.update().values(sanction=saved))
            assert confirmed_upload(generated[0], "TEST-STAMP", old_signed).status_code == 422
            with engine.begin() as c:
                saved["document_issue_history"] = history
                c.execute(state.update().values(sanction=saved))
            additional_rows = len(old_docs) + 1
            additional_issues = 1
        for doc in generated[:-1]:
            assert confirmed_upload(doc, "TEST-STAMP" if doc["estamp"] else None).status_code == 200
            with engine.connect() as c:
                assert c.execute(select(summary.c.stage)).scalar_one() == "Sanction"
        completed = confirmed_upload(generated[-1], "TEST-STAMP" if generated[-1]["estamp"] else None)
        assert completed.status_code == 200, completed.text
        assert completed.json()["next_stage"] == "Post-Ops"
        assert completed.json()["next_step"] == "eNACH Mandate"
        with engine.connect() as c:
            saved = c.execute(select(state)).mappings().one()
            assert saved["agreement"]["schedule"] == schedule
            assert saved["esign"]["mode"] == "MANUAL"
            assert c.execute(select(summary.c.sub_stage)).scalar_one() == "eNACH Mandate"
            assert len(saved["sanction"]["customer_acceptance"]["signed_documents"]) == len(generated)
            assert len(saved["sanction"].get("document_issue_history", [])) == (0 if fresh_case else 1)+additional_issues
            assert len(c.execute(select(docs)).all()) == 2+2*len(generated)+additional_rows
        # Simulate the separately tested allocation outbox restoring the same owner.
        monkeypatch.setattr(api, "role_codes", lambda user, *args: {"SANCTION", "POSTOPS"} if user == 5 else {"POSTOPS"})
        monkeypatch.setattr(api, "los_role_codes", lambda user, *args: {"SANCTION", "POSTOPS"} if user == 5 else {"POSTOPS"})
        with engine.begin() as c:
            c.execute(summary.update().values(assignee_user_id=5))
        assert client.post(base+"/agreement/generate").status_code == 409
        monkeypatch.setenv("ENVIRONMENT", "local")
        monkeypatch.setenv("EASEBUZZ_MODE", "MOCK")
        mandate = client.post(base+"/enach", json={"account_reference":"TEST-ACCOUNT","remarks":"Fixture only"})
        assert mandate.status_code == 200, mandate.text
        assert mandate.json()["approved_emi"] == schedule["emi"]
        assert mandate.json()["status"] == "PENDING"
        if scenario == "CONSOLIDATED":
            with engine.begin() as c:
                c.execute(products.update().values(configuration={"integration_mock":{"enach":"failed"}}))
            failed = client.post(base+"/enach/refresh", json={"mandate_reference":mandate.json()["mandate_reference"], "remarks":"Fixture failure"})
            assert failed.status_code == 200 and failed.json()["status"] == "FAILED", failed.text
            assert client.post(base+"/pre-disbursement-clearance", json={"remarks":"Premature clearance"}).status_code == 409
            with engine.begin() as c:
                c.execute(products.update().values(configuration={"integration_mock":{"enach":"success"}}))
            mandate = client.post(base+"/enach", json={"account_reference":"TEST-ACCOUNT","remarks":"Fixture retry","retry":True})
            assert mandate.status_code == 200, mandate.text
        refreshed = client.post(base+"/enach/refresh", json={"mandate_reference":mandate.json()["mandate_reference"], "remarks":"Fixture refresh"})
        assert refreshed.status_code == 200 and refreshed.json()["status"] == "SUCCESS", refreshed.text
        if scenario == "CONSOLIDATED":
            assert [attempt["status"] for attempt in refreshed.json()["attempts"]] == ["FAILED","SUCCESS"]
        signed_id = saved["sanction"]["customer_acceptance"]["signed_documents"][0]["id"]
        with engine.begin() as c:
            c.execute(docs.update().where(docs.c.id == signed_id).values(review_status="REJECTED"))
        assert client.post(base+"/pre-disbursement-clearance", json={"remarks":"Fixture clearance"}).status_code == 409
        with engine.begin() as c:
            c.execute(docs.update().where(docs.c.id == signed_id).values(review_status="VERIFIED"))
        cleared = client.post(base+"/pre-disbursement-clearance", json={"remarks":"Fixture clearance"})
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["stage"] == "QC"
        complete_qc_and_payout(los_public)
        return
    if scenario in ("CONFIGURED_MOCK", "CONFIGURED_UAT"):
        from app.modules.los import public as los_public
        people = [{"role":"borrower","name":"Test Borrower","email":"borrower@example.invalid","mobile":"9876543210"},
                  {"role":"co_borrower","name":"Test Co-applicant","email":"co@example.invalid","mobile":"9876543211"}]
        monkeypatch.setattr(los_public, "load_document_context", lambda *args: {"signers":people})
        templates = [
            ({"id":101,"doc_code":"ABFPL/PL/LD-02","title":"KFS","version":2,"signers":["borrower","co_borrower"],
              "signing_method":"DIGITAL","estamp":False,"requirement":"MANDATORY","workflow_configuration_id":9,
              "workflow_configuration_version":1}, pdf("configured KFS")),
            ({"id":102,"doc_code":"ABFPL/PL/LD-10","title":"Insurance","version":2,"signers":["borrower"],
              "signing_method":"DIGITAL","estamp":False,"requirement":"CONDITIONAL","workflow_configuration_id":9,
              "workflow_configuration_version":1}, pdf("configured insurance"))]
        if scenario == "CONFIGURED_MOCK":
            templates = templates[:1]
        monkeypatch.setattr(api, "render_configured_sanction_documents", lambda *args: templates)
        generate = base + "/sanction/documents/generate"
        result=client.post(generate,json={"document_language":"English","reissue_reason":"Use approved configuration"})
        assert result.status_code == 200, result.text
        issued=result.json()["documents"]
        assert len(issued) == len(templates)
        assert all(not doc["estamp"] for doc in issued)
        assert client.post(generate,json={"document_language":"English"}).json()["documents"]==issued
        assert client.post(base+"/sanction/documents/review",json={
            "documents":{str(doc["id"]):doc["sha256"] for doc in issued},"remarks":"Reviewed configured PDFs"}).status_code==200
        assert upload(issued[0]["id"],pdf("manual not allowed")).status_code==409
        body={"mode":"ESIGN","accepted_at":date.today().isoformat()+"T00:00:00","document_language":"English","confirm_mock":True}
        if scenario == "CONFIGURED_MOCK":
            monkeypatch.setenv("ENVIRONMENT","local")
            monkeypatch.setenv("SIGNDESK_ENVIRONMENT","LOCAL")
            monkeypatch.setenv("SIGNDESK_LOCAL_MODE","MOCK")
            monkeypatch.setattr(api,"request_estamp",lambda *args,**kwargs: pytest.fail("No KFS stamp may be requested"))
            assert client.post(base+"/acceptance",json=body).status_code==422
            expected=[f"{doc['id']}:{role}" for doc in issued for role in doc["signer_roles"]]
            assert client.post(base+"/acceptance",json=body|{"confirmed_mock_signers":expected[:1]}).status_code==422
            accepted=client.post(base+"/acceptance",json=body|{"confirmed_mock_signers":expected})
            assert accepted.status_code==200, accepted.text
            with engine.connect() as c:
                saved=c.execute(select(state.c.sanction)).scalar_one()["customer_acceptance"]
                assert saved["simulated"] and saved["confirmed_test_signers"]==sorted(expected)
                assert len(saved["execution_documents"])==1
                assert saved["execution_documents"][0]["stamp_reference"] is None
                assert c.execute(select(summary.c.stage,summary.c.assignee_user_id)).one()==("Post-Ops",None)
        else:
            monkeypatch.setattr(api,"signdesk_configuration",lambda *args,**kwargs: {
                "start_ready":True,"configuration_checks":[],"configured_execution_states":[]})
            coords={"borrower":{"x1":10,"y1":10,"x2":80,"y2":40},
                    "co_borrower":{"x1":100,"y1":10,"x2":170,"y2":40}}
            monkeypatch.setattr(api,"signdesk_uat_inputs",lambda *args,**kwargs:(None,None,{
                "ABFPL/PL/LD-02":coords,"ABFPL/PL/LD-10":coords}))
            monkeypatch.setattr(api,"signdesk_stamp",lambda *args: pytest.fail("No KFS stamp may be requested"))
            requests=[]
            def sign(payload):
                requests.append(payload)
                return {"docket_id":f"TEST-{len(requests)}","signers":[{
                    "signer_ref_id":x["signer_ref_id"],"reference_doc_id":x["document_to_be_signed"],
                    "signer_id":x["signer_ref_id"],"document_id":x["document_to_be_signed"],
                    "invitation_link":"https://example.invalid/sign/"+x["signer_ref_id"]}
                    for x in payload["signers_info"]]}
            monkeypatch.setattr(api,"signdesk_sign",sign)
            start=base+"/sanction/signdesk/start"
            response=client.post(start,json={"document_language":"English","confirm_uat":True})
            assert response.status_code==200,response.text
            assert len(requests)==2 and all(len(p["documents"])==1 for p in requests)
            assert [len(p["signers_info"]) for p in requests]==[2,1]
            assert client.post(start,json={"document_language":"English","confirm_uat":True}).status_code==409
            assert len(requests)==2
            assert len(client.get(link_path).json()["signers"])==3
            assert client.post(base+"/acceptance",json=body).status_code==409
            with engine.connect() as c:
                assert c.execute(select(summary.c.stage)).scalar_one()=="Sanction"
        return
    if scenario == "DIGITAL":
        monkeypatch.setenv("ENVIRONMENT","local")
        monkeypatch.setenv("SIGNDESK_ENVIRONMENT","LOCAL")
        monkeypatch.setenv("SIGNDESK_LOCAL_MODE","MOCK")
        review = client.post(base+"/sanction/documents/review", json={"documents":sanction["document_review"]["documents"],"remarks":"Reviewed both originals"})
        assert review.status_code == 200, review.text
        body={"mode":"ESIGN","accepted_at":date.today().isoformat()+"T00:00:00","document_language":"English","confirm_mock":True}
        assert client.post(base+"/acceptance",json=body|{"confirm_mock":False}).status_code == 422
        result=client.post(base+"/acceptance",json=body)
        assert result.status_code == 200, result.text
        with engine.connect() as c:
            saved=c.execute(select(state.c.sanction)).scalar_one()["customer_acceptance"]
            assert saved["simulated"] and len(saved["execution_documents"])==2
            assert c.execute(select(summary.c.stage)).scalar_one()=="Post-Ops"
        return
    if scenario in ("AUTO_UPLOAD", "AUTO_UPLOAD_BLOCKED"):
        from app.modules.documents import public as documents_public
        from app.modules.los import public as los_public
        monkeypatch.setattr(los_public, "load_document_context", lambda *_: {"product_code": "PERSONAL_EMPLOYEE"})
        def unavailable(*args, **kwargs):
            raise ValueError("Approve reusable legal section content: LD-14")
        monkeypatch.setattr(documents_public, "consolidated_sanction_readiness", unavailable)
        readiness = base + "/sanction/documents/consolidated-readiness"
        assert client.get(readiness, headers={"X-User":"7"}).status_code == 403
        blocked = client.get(readiness)
        assert blocked.status_code == 200 and blocked.json()["ready"] is False
        assert "LD-14" in blocked.json()["message"]
        assert client.get(readiness + "?document_language=Unknown").status_code == 422
        monkeypatch.setattr(documents_public, "consolidated_sanction_readiness",
            lambda *args, **kwargs: {"ready": True, "slots": [{"name": "agreement", "sections": []}]})
        ready = client.get(readiness).json()
        assert ready["ready"] and ready["execution_enabled"] is False
        preview = base + "/sanction/documents/consolidated-preview?slot=agreement"
        payload = pdf("Synthetic review copy")
        monkeypatch.setattr(documents_public, "consolidated_sanction_preview", lambda *_args, **_kwargs: {
            "pdf": payload, "sha256": sha256(payload).hexdigest(), "page_count": 1})
        assert client.get(preview, headers={"X-User":"7"}).status_code == 403
        assert client.get(preview.replace("agreement", "invalid")).status_code == 422
        rendered = client.get(preview)
        assert rendered.status_code == 200, rendered.text
        assert rendered.headers["Cache-Control"] == "no-store"
        assert rendered.json()["review_only"] is True
        assert base64.b64decode(rendered.json()["pdf_base64"]) == payload
        assert rendered.json()["file_name"].startswith("REVIEW-ONLY-")
        with engine.connect() as c:
            assert c.execute(select(state.c.sanction)).scalar_one() == sanction
            assert c.execute(select(summary.c.stage)).scalar_one() == "Sanction"
            assert len(c.execute(select(docs)).all()) == len(manifest)

        def attested_upload(source, content, original_hash, user=5):
            return client.post(f"{base}/sanction/documents/{source}/signed-copy?document_language=English",
                files={"file":("signed.pdf",content,"application/pdf")},
                data={"confirm_upload":"true", "original_sha256":original_hash}, headers={"X-User":str(user)})
        assert attested_upload(1, pdf("signed"), "stale").status_code == 409
        assert attested_upload(1, pdf("signed"), manifest[0]["sha256"], user=7).status_code == 403
        first = attested_upload(1, pdf("first signed"), manifest[0]["sha256"])
        assert first.status_code == 200, first.text
        assert first.json()["uploader_attestation"]["actor_id"] == 5
        assert not first.json().get("next_stage")
        if scenario == "AUTO_UPLOAD_BLOCKED":
            with engine.begin() as c:
                c.execute(queries.insert().values(application_id=13, status="OPEN"))
        second = attested_upload(2, pdf("second signed"), manifest[1]["sha256"])
        assert second.status_code == 200, second.text
        if scenario == "AUTO_UPLOAD_BLOCKED":
            assert second.json()["status"] == "UPLOADED_ACCEPTANCE_BLOCKED"
            assert "queries" in second.json()["message"]
            with engine.begin() as c:
                assert c.execute(select(summary.c.stage)).scalar_one() == "Sanction"
                assert c.execute(select(docs.c.review_status).where(docs.c.id == second.json()["id"])).scalar_one() == "PENDING"
                c.execute(queries.update().values(status="CLEARED"))
            accepted = accept({str(item.json()["id"]): item.json()["sha256"] for item in (first, second)})
            assert accepted.json().get("next_stage") == "Post-Ops", accepted.text
        else:
            assert second.json().get("next_stage") == "Post-Ops", second.text
        with engine.connect() as c:
            saved = c.execute(select(state.c.sanction)).scalar_one()
            assert saved["customer_acceptance"]["verified_by"] == 5
            assert c.execute(select(summary.c.stage)).scalar_one() == "Post-Ops"
            assert all(row == "VERIFIED" for row in c.execute(select(docs.c.review_status)).scalars())
        return
    assert upload(1, originals[1]).status_code == 422
    first = upload(1, pdf("first signed")).json()
    assert accept({str(first["id"]):first["sha256"]}).status_code == 422
    second = upload(2, pdf("second signed")).json()
    verified = {str(first["id"]):first["sha256"], str(second["id"]):second["sha256"]}
    replacement = upload(1, pdf("replacement signed")).json()
    assert accept(verified).status_code == 409
    verified = {str(replacement["id"]):replacement["sha256"], str(second["id"]):second["sha256"]}
    assert accept(verified, user=7).status_code == 403
    # Missing vendor config must never affect the manual path.
    monkeypatch.setattr(api, "signdesk_configuration", lambda *args, **kwargs: {"ready": False})
    legacy = tmp_path / "legacy" / "13/original.pdf"
    legacy.write_bytes(pdf("tampered"))
    failure = accept(verified)
    assert failure.status_code == 409 and "SHA-256" in failure.json()["detail"]
    with engine.connect() as c:
        assert c.execute(select(summary.c.stage)).scalar_one() == "Sanction"
        assert "sanction_fee_breakup_locked_at" not in c.execute(select(requirements.c.product_fields)).scalar_one()
        assert c.execute(select(docs.c.review_status).where(docs.c.id == replacement["id"])).scalar_one() == "PENDING"
    if scenario == "RESTORE":
        legacy.unlink()
        assert "stored file unavailable" in accept(verified).json()["detail"]
        restore = base + "/sanction/documents/1/restore-original"
        def restore_file(content, user=5):
            return client.post(restore, files={"file":("backup.pdf",content,"application/pdf")},
                data={"reason":"Recover missing original backup"}, headers={"X-User":str(user)})
        assert restore_file(originals[0], 7).status_code == 403
        assert restore_file(pdf("Different PDF")).status_code == 422
        restored = restore_file(originals[0])
        assert restored.status_code == 200, restored.text
        assert restore_file(originals[0]).status_code == 409
        with engine.connect() as c:
            row=c.execute(select(docs).where(docs.c.id==1)).mappings().one()
            assert row["sha256"]==manifest[0]["sha256"] and api.get_application_document(row["storage_key"])[0]==originals[0]
            saved=c.execute(select(state.c.sanction)).scalar_one()
            assert saved["manual_signed_documents"]["1"]["id"]==replacement["id"]
            assert saved["original_restore_history"][0]["document_id"]==1
    else:
        legacy.write_bytes(originals[0])
    if scenario == "EXTERNAL":
        legacy.unlink()
        path=base+"/sanction/documents/import-originals"
        external_order, external_kfs=pdf("external approved order"),pdf("external approved KFS")
        def import_pair(order=external_order, kfs=external_kfs, user=5, confirm="true"):
            return client.post(path,data={"document_language":"English","approval_reference":"TEST-APPROVAL",
                "reason":"Reissue missing original","confirm_approved":confirm},files={
                "sanction_order":("order.pdf",order,"application/pdf"),"kfs":("kfs.pdf",kfs,"application/pdf")},
                headers={"X-User":str(user)})
        assert import_pair(user=7).status_code==403
        assert import_pair(confirm="false").status_code==422
        assert import_pair(kfs=external_order).status_code==422
        issued=import_pair()
        assert issued.status_code==200,issued.text
        new_docs=issued.json()["documents"]
        assert accept(verified).status_code==409
        assert upload(new_docs[0]["id"],pdf("new signed")).status_code==409
        review=client.post(base+"/sanction/documents/review",json={"documents":{str(doc["id"]):doc["sha256"] for doc in new_docs},"remarks":"Reviewed external order and KFS against approved terms"})
        assert review.status_code==200,review.text
        assert client.post(base+"/acceptance",json={"mode":"ESIGN","accepted_at":date.today().isoformat()+"T00:00:00","document_language":"English","confirm_mock":True}).status_code==409
        replacement=upload(new_docs[0]["id"],pdf("external signed order")).json()
        second=upload(new_docs[1]["id"],pdf("external signed KFS")).json()
        verified={str(doc["id"]):doc["sha256"] for doc in (replacement,second)}
        with engine.connect() as c:
            saved=c.execute(select(state.c.sanction)).scalar_one()
            assert saved["document_mode"]=="EXTERNAL_APPROVED_PDFS"
            assert saved["document_issue_history"][0]["manual_signed_documents"]["1"]["id"]!=replacement["id"]
    # Exercise safe re-issue after a pending manual workflow; no previous files are deleted.
    if scenario == "REISSUE":
        from app.modules.los import public as los_public
        monkeypatch.setattr(los_public, "load_document_context", lambda *args: {})
        monkeypatch.setattr(api, "render_configured_sanction_documents", lambda *args, **kwargs: [
            ({"id":101, "doc_code":"ABFPL/PL/LD-02", "title":"KFS", "version":2, "signers":["borrower"],
              "signing_method":"BOTH","estamp":False,"requirement":"MANDATORY","workflow_configuration_id":9,
              "workflow_configuration_version":1}, pdf("new KFS")),
            ({"id":102, "doc_code":"ABFPL/PL/LD-10", "title":"Insurance", "version":2, "signers":["borrower","co_borrower"],
              "signing_method":"BOTH","estamp":False,"requirement":"CONDITIONAL","workflow_configuration_id":9,
              "workflow_configuration_version":1}, pdf("new insurance"))])
        generate = base + "/sanction/documents/generate"
        assert client.post(generate, json={"document_language":"English"}).status_code == 409
        assert client.post(generate, json={"document_language":"English","reissue_reason":"Recover reviewed files"}, headers={"X-User":"7"}).status_code == 403
        issued = client.post(generate, json={"document_language":"English","reissue_reason":"Recover reviewed files"})
        assert issued.status_code == 200, issued.text
        new_docs = issued.json()["documents"]
        assert {d["category"] for d in new_docs} == {"SANCTION_TEMPLATE","KFS"}
        assert client.post(generate,json={"document_language":"English"}).json()["documents"] == new_docs
        assert client.post(generate,json={"document_language":"Telugu"}).status_code == 409
        assert accept(verified).status_code == 409
        with engine.connect() as c:
            saved = c.execute(select(state.c.sanction)).scalar_one()
            assert saved["document_issue_history"][0]["manual_signed_documents"]["1"]["id"] == replacement["id"]
            assert "manual_signed_documents" not in saved and "document_review" not in saved
            assert c.execute(select(docs.c.review_status).where(docs.c.id == replacement["id"])).scalar_one() == "REJECTED"
            old = c.execute(select(docs.c.storage_key).where(docs.c.id == replacement["id"])).scalar_one()
            assert api.get_private_object(old)[0].startswith(b"%PDF-")
        assert upload(new_docs[0]["id"], pdf("new signed")).status_code == 409
        review = client.post(base+"/sanction/documents/review", json={"documents":{str(d["id"]):d["sha256"] for d in new_docs},"remarks":"Reviewed both new PDFs"})
        assert review.status_code == 200, review.text
        assert upload(1, pdf("old signed")).status_code == 422
        assert upload(new_docs[0]["id"], api.get_private_object(old)[0]).status_code == 422
        assert upload(new_docs[0]["id"], originals[0]).status_code == 422
        replacement = upload(new_docs[0]["id"], pdf("new signed order")).json()
        second = upload(new_docs[1]["id"], pdf("new signed KFS")).json()
        verified = {str(d["id"]):d["sha256"] for d in (replacement, second)}
        assert accept(verified).status_code == 422
        confirmed_manual.extend(f"{doc['id']}:{role}" for doc in new_docs for role in doc["signer_roles"])
    result = accept(verified)
    assert result.status_code == 200, result.text
    assert result.json()["next_stage"] == "Post-Ops"
    assert result.json()["fee_breakup_locked"] is True
    # Restore real configuration service for downstream MOCK tests.
    from app.modules.integration_adapter.public import signdesk_configuration
    monkeypatch.setattr(api, "signdesk_configuration", signdesk_configuration)
    with engine.connect() as c:
        if scenario == "RESTORE":
            assert c.execute(select(docs.c.review_status).where(docs.c.id == 1)).scalar_one() == "VERIFIED"
        assert c.execute(select(requirements.c.product_fields)).scalar_one()["sanction_fee_breakup_locked_at"]
        assert c.execute(select(summary.c.stage, summary.c.sub_stage)).one() == ("Post-Ops","Agreement Generation")
        assert c.execute(select(summary.c.assignee_user_id)).scalar_one() is None
        assert c.execute(select(state.c.sanction)).scalar_one()["workflow_owner_id"] == 5
        assert c.execute(select(state.c.step_state)).scalar_one()["Customer Acceptance"] == "Completed"
        assert c.execute(select(history.c.to_stage)).scalar_one() == "Post-Ops"
        assert c.execute(select(allocation.c.stage_code)).scalar_one_or_none() == "Post-Ops"
        assert c.execute(select(docs.c.review_status).where(docs.c.id == first["id"])).scalar_one() == "REJECTED"
        assert c.execute(select(docs.c.review_status).where(docs.c.id == replacement["id"])).scalar_one() == "VERIFIED"
    assert accept(verified).status_code == 409

    # The real route and DB transition are exercised; template PDF renderer is an
    # isolated test fixture, not an approved customer agreement or vendor call.
    from app.modules.los import public as los_public
    monkeypatch.setattr(los_public, "load_document_context", lambda *args: {"schedule":{"schedule":[], "emi":"879.16"}})
    monkeypatch.setattr(api, "render_approved_sanction_documents", lambda context, language, execution_stage:
        [({"id":9,"doc_code":"TEST-AGREEMENT","title":"Test agreement","signers":["borrower"]},pdf("approved agreement test"))]
        if execution_stage=="POST_OPS" and language=="EN" else [])
    monkeypatch.setattr(api, "has_approved_postops_policy", lambda *args: scenario == "EXTERNAL")
    configured_postops = scenario in ("REISSUE", "EXTERNAL")
    if configured_postops:
        monkeypatch.setattr(api, "render_configured_postops", lambda *args: [
            ({ "id": i, "doc_code": code, "title": title, "version": 1, "signers": roles,
               "signing_method": "BOTH", "estamp": True, "workflow_configuration_id": 9,
               "workflow_configuration_version": 1}, pdf(title))
            for i, code, title, roles in [(9,"TEST-AGREEMENT","Consolidated agreement",["borrower","company"]),
                                          (10,"TEST-DEED","Deed of Guarantee",["guarantor"])]])
    # Simulate the approved allocation outbox result; allocation selection is tested separately.
    monkeypatch.setattr(api, "role_codes", lambda user,*args: {"SANCTION","POSTOPS","DISBURSEMENT"} if user==5 else {"QC"} if user in (10,11) else {"DISBURSEMENT","SUPER_ADMIN"} if user==13 else {"DISBURSEMENT"} if user in (12,14) else {"POSTOPS"})
    monkeypatch.setattr(api, "los_role_codes", lambda user,*args: {"SANCTION","POSTOPS","DISBURSEMENT"} if user==5 else {"QC"} if user in (10,11) else {"DISBURSEMENT","SUPER_ADMIN"} if user==13 else {"DISBURSEMENT"} if user in (12,14) else {"POSTOPS"})
    with engine.begin() as c:
        c.execute(summary.update().values(assignee_user_id=5))
    assert client.post(base+"/agreement/generate",headers={"X-User":"8"}).status_code == 403
    headers={"X-User":"5"}
    # Real HTTP readiness and generation guards give a safe blocker when the
    # local documents migration has not been applied, never a generic 500.
    from sqlalchemy.exc import NoSuchTableError
    def missing_schema(*args, **kwargs):
        raise NoSuchTableError("documents_workflow_configurations")
    with monkeypatch.context() as patch:
        patch.setattr(api, "has_approved_postops_policy", missing_schema)
        patch.setattr(api, "prepare_configured_postops", missing_schema)
        patch.setattr(api, "render_configured_postops", missing_schema)
        blocked = client.get(base+"/agreement/readiness", headers=headers)
        assert blocked.status_code == 200
        assert blocked.json()["ready"] is False
        assert blocked.json()["code"] == "CONFIGURATION_UNAVAILABLE"
        assert "documents_workflow_configurations" not in blocked.text
        assert client.post(base+"/agreement/generate", headers=headers).status_code == 503
        with engine.connect() as c:
            assert c.execute(select(state.c.agreement)).scalar_one() is None
    # A legacy accepted Personal/Employee case cannot generate a new pack
    # through the superseded mapping, even if it still has an approved legacy mapping.
    with monkeypatch.context() as patch:
        patch.setattr(los_public, "load_document_context", lambda *args: {"product_code":"PERSONAL_EMPLOYEE"})
        patch.setattr(api, "has_approved_postops_policy", lambda *args: False)
        def needs_policy(*args, **kwargs):
            raise ValueError("Approve the product, sub-product and language PDF configuration in Masters.")
        patch.setattr(api, "prepare_configured_postops", needs_policy)
        patch.setattr(api, "render_configured_postops", needs_policy)
        patch.setattr(api, "render_approved_sanction_documents", lambda *args, **kwargs: pytest.fail("Legacy generation invoked"))
        readiness = client.get(base+"/agreement/readiness", headers=headers)
        assert readiness.json()["ready"] is False
        assert "Approve the product" in readiness.json()["message"]
        assert client.post(base+"/agreement/generate", headers=headers).status_code == 422
        with engine.connect() as c:
            assert c.execute(select(state.c.agreement)).scalar_one() is None
    # Successful readiness needs the same approved template metadata as generation.
    from app.modules.documents import public as doc_public
    ready_template = [{"id":9,"doc_code":"TEST-AGREEMENT","title":"Test agreement","version":1}]
    with monkeypatch.context() as patch:
        patch.setattr(api, "prepare_configured_postops", lambda *args: ({}, ready_template))
        patch.setattr(doc_public, "prepare_workflow_documents", lambda *args: ({}, ready_template))
        readiness=client.get(base+"/agreement/readiness",headers=headers)
        assert readiness.status_code==200 and readiness.json()["ready"] is True
        assert readiness.json()["templates"][0]["id"]==9
    if scenario == "EXTERNAL":
        with engine.begin() as c:
            c.execute(queries.insert().values(application_id=13, status="OPEN"))
        readiness=client.get(base+"/agreement/readiness", headers=headers)
        assert readiness.json()["code"] == "OPEN_QUERIES"
        blocked=client.post(base+"/agreement/generate", headers=headers)
        assert blocked.status_code==409 and "Query tab" in blocked.json()["detail"]
        with engine.begin() as c:
            assert c.execute(select(state.c.agreement)).scalar_one() is None
            c.execute(queries.update().values(status="CLEARED"))
    generated=client.post(base+"/agreement/generate",headers=headers)
    assert generated.status_code==200, generated.text
    agreement=generated.json()["documents"][0]
    if configured_postops:
        assert len(generated.json()["documents"]) == 2
        assert agreement["template_version_id"] == 9
        assert client.post(base+"/agreement/generate",headers=headers).status_code == 409
    else:
        assert agreement["templates"][0]["id"]==9
    checks = {key: True for key in ("sanction_terms","kfs","fee_breakup","sanction_acceptance")}
    if configured_postops:
        assert client.post(base+"/agreement/verify",headers=headers,json={"checks":checks,"remarks":"Reviewed"}).status_code == 422
        checks.update(parties=True,schedule=True)
    verified=client.post(base+"/agreement/verify",headers=headers,json={"checks":checks,"remarks":"Reviewed"})
    assert verified.status_code==200, verified.text
    monkeypatch.setenv("ENVIRONMENT","production")
    monkeypatch.setenv("SIGNDESK_ENVIRONMENT","PRODUCTION")
    monkeypatch.setenv("SIGNDESK_PRODUCTION_MODE","MOCK")
    blocked=client.post(base+"/esign",headers=headers,json={"remarks":"Test only","confirm_mock":True})
    assert blocked.status_code==409
    if agreement_mode=="MANUAL" and configured_postops:
        for index, doc in enumerate(generated.json()["documents"]):
            path = base+f"/agreement/documents/{doc['id']}/manual"
            file = {"file":("signed.pdf",pdf("signed "+doc["title"]),"application/pdf")}
            assert client.post(path,headers=headers,files=file,data={"confirmed_signers":doc["signers"],"confirm_stamp":"false"}).status_code == 422
            signed = client.post(path,headers=headers,files=file,data={"confirmed_signers":doc["signers"],"confirm_stamp":"true"})
            assert signed.status_code == 200, signed.text
            if index == 0:
                assert signed.json()["status"] == "SIGNING_PENDING"
                assert client.post(path,headers=headers,files=file,data={"confirmed_signers":doc["signers"],"confirm_stamp":"true"}).status_code == 409
    elif agreement_mode=="MANUAL":
        url=base+"/agreement/signed-copy?source_sha256="+agreement["sha256"]
        file={"file":("signed.pdf",pdf("manual signed agreement"),"application/pdf")}
        assert client.post(url,headers=headers,files=file).status_code==422
        assert client.post(base+"/agreement/signed-copy?source_sha256=stale&confirm_manual=true",headers=headers,files=file).status_code==409
        signed=client.post(url+"&confirm_manual=true",headers=headers,files=file)
    else:
        monkeypatch.setenv("ENVIRONMENT","local")
        monkeypatch.setenv("SIGNDESK_ENVIRONMENT","LOCAL")
        monkeypatch.setenv("SIGNDESK_LOCAL_MODE","MOCK")
        if configured_postops:
            for index, doc in enumerate(generated.json()["documents"]):
                path = base+f"/agreement/documents/{doc['id']}/mock"
                assert client.post(path,headers=headers,json={"remarks":"Test only","confirm_mock":True}).status_code == 422
                signed = client.post(path,headers=headers,json={"remarks":"Test only","confirm_mock":True,"confirmed_signers":doc["signers"]})
                assert signed.status_code == 200, signed.text
                if index == 0:
                    assert signed.json()["status"] == "SIGNING_PENDING"
                    assert client.post(path,headers=headers,json={"remarks":"Test only","confirm_mock":True,"confirmed_signers":doc["signers"]}).status_code == 409
        else:
            signed=client.post(base+"/esign",headers=headers,json={"remarks":"Test only","confirm_mock":True})
    assert signed.status_code==200, signed.text
    assert signed.json()["mode"]==agreement_mode
    with engine.connect() as c:
        assert c.execute(select(summary.c.sub_stage)).scalar_one()=="eNACH Mandate"
        saved_agreement=c.execute(select(state.c.agreement)).scalar_one()
        saved=next(iter(saved_agreement["signed_documents"].values())) if configured_postops else saved_agreement["signed_document"]
        dbdoc=c.execute(select(docs).where(docs.c.id==saved["id"])).mappings().one()
        content,_=api.get_private_object(dbdoc["storage_key"])
        assert sha256(content).hexdigest()==saved["sha256"]
        pages=PdfReader(BytesIO(content)).pages
        assert len(pages)==(2 if configured_postops and agreement_mode=="MOCK" else 1)
        if agreement_mode=="MOCK":
            assert "MOCK ESIGN - NOT LEGALLY SIGNED" in pages[0].extract_text()
            assert dbdoc["review_status"]=="PENDING"
        else:
            assert dbdoc["review_status"]=="VERIFIED"

    # Test-only mandate branch: the verified agreement advances to clearance,
    # but a missing verified KFS still blocks clearance.
    monkeypatch.setenv("ENVIRONMENT","local")
    monkeypatch.setenv("SIGNDESK_ENVIRONMENT","LOCAL")
    monkeypatch.setenv("SIGNDESK_LOCAL_MODE","MOCK")
    with engine.begin() as c:
        c.execute(meta.tables["application_sections"].insert().values(application_id=13,section_code="borrower",
            payload={"kyc_verified":{"bank_name":"Test Bank","account_last_four":"1234"}}))
    body={"account_reference":"TEST-1234","remarks":"Test only"}
    monkeypatch.setenv("EASEBUZZ_MODE","DISABLED")
    assert client.post(base+"/enach",headers=headers,json=body).status_code == 409
    monkeypatch.setenv("EASEBUZZ_MODE","MOCK")
    assert client.post(base+"/enach",headers=headers,json={**body,"account_reference":"TEST-9999"}).status_code == 422
    def register_and_refresh(data, expected):
        created = client.post(base+"/enach", headers=headers, json=data)
        assert created.status_code == 200, created.text
        pending = created.json()
        assert pending["status"] == "PENDING"
        reference = pending["mandate_reference"]
        refresh_body = {"mandate_reference": reference, "remarks": "Check test authorization"}
        with engine.connect() as c:
            assert c.execute(select(summary.c.sub_stage)).scalar_one() == "eNACH Mandate"
        assert client.post(base+"/enach", headers=headers, json={**data,"retry":True}).status_code == 409
        assert client.post(base+"/enach/refresh", headers=headers, json={**refresh_body,"mandate_reference":"NACH-STALE"}).status_code == 409
        assert client.post(base+"/enach/refresh", headers={"X-User":"8"}, json=refresh_body).status_code == 403
        with engine.begin() as c:
            old_agreement=c.execute(select(state.c.agreement)).scalar_one()
            c.execute(state.update().values(agreement=dict(old_agreement,schedule=dict(old_agreement["schedule"],emi="999"))))
        assert client.post(base+"/enach/refresh", headers=headers, json=refresh_body).status_code == 409
        with engine.begin() as c:
            c.execute(state.update().values(agreement=old_agreement))
        monkeypatch.setenv("EASEBUZZ_MODE","DISABLED")
        assert client.post(base+"/enach/refresh", headers=headers, json=refresh_body).status_code == 409
        monkeypatch.setenv("EASEBUZZ_MODE","MOCK")
        result = client.post(base+"/enach/refresh", headers=headers, json=refresh_body)
        assert result.status_code == 200, result.text
        assert result.json()["status"] == expected
        assert result.json()["mandate_reference"] == reference
        assert result.json()["timeline"][0]["status"] == "PENDING"
        if expected != "PENDING":
            assert result.json()["timeline"][-1]["status"] == expected
            assert client.post(base+"/enach/refresh", headers=headers, json=refresh_body).status_code == 409
        return result
    if scenario == "RESTORE":
        with engine.begin() as c:
            c.execute(products.update().values(configuration={"integration_mock":{"enach":"failed"}}))
        with engine.begin() as c:
            pinned_sanction=c.execute(select(state.c.sanction)).scalar_one()
            legacy_sanction={key:value for key,value in pinned_sanction.items() if key!="workflow_owner_id"}
            c.execute(state.update().values(sanction=legacy_sanction))
        assert client.post(base+"/enach",headers={"X-User":"8"},json=body).status_code == 403
        with engine.begin() as c:
            c.execute(summary.update().values(assignee_user_id=None))
        assert client.post(base+"/enach",headers=headers,json=body).status_code == 403
        with engine.begin() as c:
            c.execute(summary.update().values(assignee_user_id=5))
        mandate=register_and_refresh(body, "FAILED")
        assert client.post(base+"/enach",headers=headers,json=body).status_code == 409
        mandate=register_and_refresh({**body,"retry":True}, "FAILED")
        assert len(mandate.json()["attempts"]) == 2
        fallback_body={**body,"fallback_mode":"PDC","fallback_details":{"evidence_reference":"TEST-PDC"}}
        checker={"X-User":"9"}
        decision={"approve":True,"remarks":"Reviewed"}
        assert client.post(base+"/enach/fallback",headers={"X-User":"8"},json=fallback_body).status_code == 403
        assert client.post(base+"/enach/fallback",headers=headers,json={**fallback_body,"account_reference":"TEST-9999"}).status_code == 422
        fallback=client.post(base+"/enach/fallback",headers=headers,json=fallback_body)
        assert fallback.status_code == 200, fallback.text
        saved=fallback.json()
        assert saved["mandate_binding"]["mandate_reference"] == mandate.json()["mandate_reference"]
        assert client.post(base+"/enach/fallback/decision",headers=headers,json=decision).status_code == 403
        with engine.begin() as c:
            old_agreement=c.execute(select(state.c.agreement)).scalar_one()
            old_mandate=c.execute(select(state.c.enach)).scalar_one()
            c.execute(state.update().values(agreement=dict(old_agreement,schedule=dict(old_agreement["schedule"],emi="999"))))
        assert client.post(base+"/enach/fallback/decision",headers=checker,json=decision).status_code == 409
        with engine.begin() as c:
            c.execute(state.update().values(agreement=old_agreement,enach=dict(old_mandate,mandate_reference="NACH-STALE")))
        assert client.post(base+"/enach/fallback/decision",headers=checker,json=decision).status_code == 409
        with engine.begin() as c:
            c.execute(state.update().values(enach=old_mandate,fallback_payment={key:value for key,value in saved.items() if key!="mandate_binding"}))
        assert client.post(base+"/enach/fallback/decision",headers=checker,json=decision).status_code == 409
        with engine.connect() as c:
            assert c.execute(select(summary.c.sub_stage)).scalar_one()=="eNACH Mandate"
            assert c.execute(select(state.c.fallback_payment)).scalar_one()["status"]=="PENDING"
        assert client.post(base+"/enach/fallback/decision",headers=checker,json={**decision,"approve":False}).status_code == 200
        assert client.post(base+"/enach/fallback",headers=headers,json=fallback_body).status_code == 200
        assert client.post(base+"/enach/fallback/decision",headers=checker,json=decision).status_code == 200
        with engine.begin() as c:
            c.execute(state.update().values(sanction=pinned_sanction))
    else:
        if scenario == "EXTERNAL":
            with engine.begin() as c:
                c.execute(products.update().values(configuration={"integration_mock":{"enach":"pending"}}))
            pending=register_and_refresh(body, "PENDING")
            with engine.begin() as c:
                c.execute(products.update().values(configuration={"integration_mock":{"enach":"failed"}}))
            failed=client.post(base+"/enach/refresh",headers=headers,json={"mandate_reference":pending.json()["mandate_reference"],"remarks":"Fixture failure"})
            assert failed.status_code == 200 and failed.json()["status"] == "FAILED", failed.text
            with engine.begin() as c:
                c.execute(products.update().values(configuration={"integration_mock":{"enach":"success"}}))
            body["retry"] = True
        mandate=register_and_refresh(body, "SUCCESS")
        assert mandate.json()["approved_emi"] == "879.16"
        if scenario == "EXTERNAL":
            assert [item["status"] for item in mandate.json()["attempts"]] == ["FAILED","SUCCESS"]
    with engine.begin() as c:
        c.execute(docs.update().where(docs.c.category=="KFS").values(review_status="REJECTED"))
    clearance=client.post(base+"/pre-disbursement-clearance",headers=headers,json={"remarks":"Test clearance"})
    assert clearance.status_code==409, clearance.text
    assert "KFS" in clearance.json()["detail"]
    with engine.connect() as c:
        assert c.execute(select(summary.c.sub_stage)).scalar_one()=="Pre-disbursement Clearance"

    # Restore the verified status from the recorded acceptance, then verify the
    # successful route advances the actual case to QC (not merely a UI label).
    with engine.begin() as c:
        c.execute(docs.update().where(docs.c.category=="KFS").values(review_status="VERIFIED"))
    cleared=client.post(base+"/pre-disbursement-clearance",headers=headers,json={"remarks":"Verified test evidence"})
    assert cleared.status_code==200, cleared.text
    assert cleared.json()["stage"]=="QC"
    with engine.connect() as c:
        assert c.execute(select(summary.c.sub_stage)).scalar_one()=="QC Checklist"


    if scenario != "EXTERNAL":
        return
    complete_qc_and_payout(los_public)


def test_mock_payout_watermark_does_not_claim_legal_signature():
    from io import BytesIO

    from pypdf import PdfReader
    from reportlab.pdfgen import canvas

    from app.modules.los.services.sanction_execution import mock_payout_pdf
    buffer = BytesIO()
    doc = canvas.Canvas(buffer)
    doc.drawString(30, 500, "Test welcome")
    doc.showPage()
    doc.drawString(30, 500, "Test schedule")
    doc.save()
    reader = PdfReader(BytesIO(mock_payout_pdf(buffer.getvalue())))
    assert len(reader.pages) == 2
    assert all("MOCK PAYOUT - NOT A REAL DISBURSEMENT" in page.extract_text() for page in reader.pages)
