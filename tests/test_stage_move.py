"""Stage Move transaction, permissions and elapsed-time regression tests on migrated tables."""
from datetime import datetime, timedelta

from contextlib import contextmanager
import pytest
import sqlalchemy as sa
from fastapi import HTTPException

from app.modules.los.services import stage_move as service
from test_case_data_rework import migrated, scenario


@pytest.fixture
def workspace(scenario, monkeypatch):
    connection, tables = scenario
    class Database:
        @contextmanager
        def begin(self):
            with connection.begin_nested():
                yield connection
    monkeypatch.setattr(service, "table", lambda _, name: tables[name])
    monkeypatch.setattr(service, "database", lambda _: Database())
    monkeypatch.setenv("SESSION_SECRET", "stage-move-local-test-key-0123456789")
    roles = {5: {"POSTOPS"}, 6: {"PREOPS"}, 7: {"CREDIT"}, 8: {"ADMIN"}, 9: {"SM"}}
    monkeypatch.setattr(service, "los_role_codes", lambda user, branch: roles.get(user, set()))
    monkeypatch.setattr(service, "role_codes", lambda user, branch: set())
    monkeypatch.setattr(service, "active_los_employees", lambda wanted: {i: str(i) for i, grants in roles.items() if wanted & grants})
    def record():
        row = dict(connection.execute(sa.select(tables["los_summary"]).where(tables["los_summary"].c.application_id==900)).mappings().one())
        return row | {"id": 900, "branch_id": 1, "user_id": 5, "application_number": "CORRECTION-900", "product_code": "LAP"}
    return connection, tables, record, roles


def start(record):
    return service.start_move(record(), 5, "Pre-Ops", ["Review bank account"], "request-12345", "Post-Ops", "eNACH Mandate")


def test_reply_return_and_stale(workspace):
    conn, tables, record, _ = workspace
    move = start(record)
    assert record()["stage"] == "Pre-Ops"
    assert service.open_move(conn, 900)["id"] == move["id"]
    with pytest.raises(HTTPException) as exc:
        service.require_no_open_move(conn, 900)
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException) as exc:
        service.respond(record(), 7, move["id"], 1, "Not my stage", "REPLIED")
    assert exc.value.status_code == 403
    updated = service.add_issues(record(), 5, move["id"], 1, ["Confirm account ownership"])
    assert updated["version"] == 2
    with pytest.raises(HTTPException) as exc:
        service.respond(record(), 6, move["id"], 1, "Checked", "REPLIED")
    assert exc.value.status_code == 409
    result = service.respond(record(), 6, move["id"], 2, "Checked without data change", "REPLIED")
    assert result["status"] == "RETURNED"
    assert record()["stage"] == "Post-Ops"
    assert record()["sub_stage"] == "eNACH Mandate"
    assert service.active_move(conn, 900) is None
    assert conn.scalar(sa.select(sa.func.count()).select_from(tables["stage_move_notifications"])) >= 2


def test_material_change_supersedes_approvals(workspace):
    conn, tables, record, _ = workspace
    move = start(record)
    req=tables["loan_requirement"]
    conn.execute(req.update().where(req.c.application_id==900).values(requested_amount=180000))
    result=service.respond(record(), 6, move["id"], 1, "Corrected requested amount", "REPLIED")
    assert result["status"] == "REAPPROVAL"
    assert record()["stage"] == "Credit"
    assert conn.scalar(sa.select(tables["credit_decisions"].c.status)) == "SUPERSEDED"
    assert conn.scalar(sa.select(tables["application_documents"].c.review_status).where(tables["application_documents"].c.category=="KFS")) == "SUPERSEDED"
    assert conn.scalar(sa.select(tables["case_data_changes"].c.action)) == "STAGE_MOVE_REAPPROVAL"


def test_cancel_and_notification_failure_atomic(workspace, monkeypatch):
    conn,tables,record,_=workspace
    from unittest.mock import Mock
    with monkeypatch.context() as mp:
        mp.setattr(service, "_event", Mock(side_effect=RuntimeError("Failed notification write")))
        with pytest.raises(RuntimeError):
            start(record)
        assert record()["stage"]=="Post-Ops"
        assert service.active_move(conn,900) is None
    move=start(record)
    result=service.respond(record(),8,move["id"],1,"Incorrect target selected","CANCEL")
    assert result["status"]=="CANCELLED"
    assert record()["stage"]=="Post-Ops"


def test_closed_cannot_move(workspace):
    conn,tables,record,_=workspace
    conn.execute(tables["los_summary"].update().where(tables["los_summary"].c.application_id==900).values(status="Completed"))
    with pytest.raises(HTTPException) as exc:
        start(record)
    assert exc.value.status_code==423


def test_repeat_visits_use_actual_elapsed():
    start=datetime(2026,12,1)
    events=[{"id":1,"from_stage":"Application","to_stage":"Pre-Ops","created_at":start+timedelta(hours=1)},
            {"id":2,"from_stage":"Pre-Ops","to_stage":"Credit","created_at":start+timedelta(hours=2)},
            {"id":3,"from_stage":"Credit","to_stage":"Pre-Ops","created_at":start+timedelta(hours=3)},
            {"id":4,"from_stage":"Pre-Ops","to_stage":"Credit","created_at":start+timedelta(hours=5)}]
    tat=service.elapsed_visits(start,events,"Credit","Assigned",start+timedelta(hours=6))
    assert tat["total_seconds"]==21600
    assert tat["stage_totals"]["Pre-Ops"]==10800
    assert len(tat["visits"])==5 and tat["visits"][-1]["open"]


def test_multiple_moves_and_no_eligible_alert(workspace, monkeypatch):
    conn,tables,record,roles=workspace
    roles.pop(6)
    move=start(record)
    notifications=conn.execute(sa.select(tables["stage_move_notifications"])).mappings().all()
    assert any(n["recipient_id"]==8 and "No eligible" in n["message"] for n in notifications)
    # Same idempotency key returns existing request, distinct key is rejected.
    again=service.start_move(record(),5,"Pre-Ops",["Review bank account"],"request-12345","Post-Ops","eNACH Mandate")
    assert again["id"]==move["id"]
    with pytest.raises(HTTPException) as exc:
        service.start_move(record(),5,"Pre-Ops",["Another issue"],"request-67890","Pre-Ops",record()["sub_stage"])
    assert exc.value.status_code==409
    service.respond(record(),5,move["id"],1,"No available target user","CANCEL")


def test_stage_move_is_not_forward_gate_bypass(workspace):
    conn,tables,record,_=workspace
    conn.execute(tables["los_summary"].update().where(tables["los_summary"].c.application_id==900).values(
        stage="Pre-Ops",sub_stage="Document Scrutiny",assignee_user_id=6,status="Submitted"))
    with pytest.raises(HTTPException) as exc:
        service.start_move(record(),6,"Credit",["Incomplete verification"],"request-forward","Pre-Ops","Document Scrutiny")
    assert exc.value.status_code==409
    assert record()["stage"]=="Pre-Ops"


def test_http_routes_validate_and_preserve_assignment(workspace, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.modules.los.api import stage_move as routes
    conn,tables,record,roles=workspace
    actor=[5]
    app=FastAPI()
    app.include_router(routes.create_stage_move_router(lambda:actor[0], lambda *args, **kwargs:record(), lambda _:{"items":[]}))
    client=TestClient(app)
    path="/api/branches/1/cases/CORRECTION-900/stage-move"
    payload={"target_stage":"Credit","request_id":"api-test-0001","expected_stage":"Post-Ops","expected_step":"eNACH Mandate","issues":[""]}
    assert client.post(path,json=payload).status_code==422
    payload["issues"]=["Review income"]
    actor[0]=9
    assert client.post(path,json=payload).status_code==403
    actor[0]=5
    response=client.post(path,json=payload)
    assert response.status_code==201,response.text
    move=response.json()
    assert record()["stage"]=="Credit"
    actor[0]=6
    assert client.post(path+f'/{move["id"]}/reply',json={"version":1,"message":"Not assigned to target stage"}).status_code==403
    actor[0]=7
    response=client.post(path+f'/{move["id"]}/reply',json={"version":1,"message":"All checked; no changes required"})
    assert response.status_code==200,response.text
    assert response.json()["status"]=="RETURNED"
    assert client.post(path+f'/{move["id"]}/reply',json={"version":1,"message":"Duplicate reply"}).status_code in (403,409)


@pytest.mark.parametrize("role,stages",[
    ("PREOPS",{"Application","Pre-Ops"}),("PREOPS_OFFER",{"Application","Pre-Ops"}),
    ("CREDIT_ANALYST",{"Credit","Pre-Sanction"}),("CREDIT_MANAGER",{"Credit","Pre-Sanction"}),
    ("PRESANCTION",{"Credit","Pre-Sanction"}),("SANCTION",{"Sanction","Post-Ops","QC","Disbursal"}),
    ("POSTOPS",{"Sanction","Post-Ops","QC","Disbursal"}),("QC",{"Sanction","Post-Ops","QC","Disbursal"}),
    ("DISBURSEMENT",{"Sanction","Post-Ops","QC","Disbursal"}),
])
def test_global_stage_visibility_does_not_include_other_groups(role,stages):
    for stage in service.rework.ORDER:
        assert service.can_view_los_stage({role},stage,local_roles=set()) == (stage in stages)


def test_material_change_before_first_approval_returns_to_normal_credit(workspace):
    conn,tables,record,roles=workspace
    conn.execute(tables["credit_decisions"].delete())
    conn.execute(tables["credit_appraisal_draft_heads"].update().values(status="DRAFT"))
    conn.execute(tables["post_sanction_workflow_state"].delete())
    conn.execute(tables["application_documents"].delete().where(tables["application_documents"].c.stage=="Sanction"))
    conn.execute(tables["los_summary"].update().values(stage="Credit",sub_stage="CAM (Credit Appraisal Memo)",status="Assigned",assignee_user_id=7))
    move=service.start_move(record(),7,"Pre-Ops",["Correct requested amount"],"before-approval","Credit","CAM (Credit Appraisal Memo)")
    conn.execute(tables["loan_requirement"].update().values(requested_amount=190000))
    result=service.respond(record(),6,move["id"],1,"Corrected amount","REPLIED")
    assert result["status"]=="RETURNED"
    assert record()["stage"]=="Credit"
    assert conn.scalar(sa.select(sa.func.count()).select_from(tables["credit_decisions"]))==0
