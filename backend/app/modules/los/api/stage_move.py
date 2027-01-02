"""Unified Stage Move API; existing case URLs keep their branch identifier for routing."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from typing import Literal

from app.shared.db import database, table
from app.modules.identity_org.public import los_role_codes, stage_roles, active_los_employees, employee_brief
from app.modules.los.services import stage_move as service


class Issues(BaseModel):
    issues: list[str] = Field(min_length=1, max_length=20)

    @field_validator("issues")
    @classmethod
    def valid_issues(cls, values):
        messages = [value.strip() for value in values]
        if any(not 3 <= len(value) <= 500 for value in messages):
            raise ValueError("Each issue must contain 3 to 500 characters.")
        return list(dict.fromkeys(messages))


class CreateMove(Issues):
    target_stage: Literal["Pre-Ops", "Credit", "Post-Ops"]
    request_id: str = Field(min_length=8, max_length=80)
    expected_stage: str
    expected_step: str


class UpdateMove(BaseModel):
    version: int = Field(gt=0)
    message: str = Field(min_length=3, max_length=2000)

    @field_validator("message")
    @classmethod
    def nonempty(cls, value):
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Enter a meaningful reason/reply.")
        return value


class AddIssues(Issues):
    version: int = Field(gt=0)


def create_stage_move_router(actor_dependency, case_loader, application_readiness):
    router = APIRouter(prefix="/api", tags=["Stage Move"])
    path = "/branches/{branch}/cases/{number}/stage-move"

    @router.get(path)
    def workspace(branch: int, number: str, user: int = Depends(actor_dependency)):
        record = case_loader(branch, number, user, allow_unavailable=True)
        with database("los").connect() as connection:
            if not service.installed(connection):
                raise HTTPException(503, "Stage Move migration 0054 is required.")
            moves, events, history = (table("los", name) for name in ("stage_moves", "stage_move_events", "stage_history"))
            rows = [dict(r) for r in connection.execute(select(moves).where(
                moves.c.application_id == record["id"]).order_by(moves.c.id.desc())).mappings()]
            movement = [dict(r) for r in connection.execute(select(history).where(
                history.c.application_id == record["id"]).order_by(history.c.created_at, history.c.id)).mappings()]
            master = table("los", "workflow_master")
            config = connection.scalar(select(master.c.configuration).where(master.c.id == 1)) or {}
            flow = (config.get("products") or {}).get(record["product_code"]) or config
            configured_stage = next((item for item in flow.get("stages", []) if item.get("label") == record["stage"]), {})
            timeline = [dict(r) for r in connection.execute(select(events).where(
                events.c.move_id.in_([row["id"] for row in rows])).order_by(events.c.id)).mappings()] if rows else []
        active = next((row for row in rows if row["active_application_id"] == record["id"]), None)
        roles = los_role_codes(user, branch)
        recipients = active_los_employees(stage_roles(active["target_stage"] if active and active["status"] == "OPEN" else record["stage"]))
        names = {}
        for actor in {r["actor_id"] for r in timeline + movement if r.get("actor_id") is not None}:
            names[actor] = (employee_brief(user, branch, actor) or {}).get("full_name") or f"Employee {actor}"
        for row in timeline + movement:
            row["actor_name"] = names.get(row.get("actor_id"), "System")
        pending_items = []
        if record["stage"] == "Application" and not record.get("product_configuration_unavailable"):
            check = application_readiness(record)
            pending_items = [{**item, "eligible_role": "SM / BM"} for item in check.get("items", []) if not item.get("done")]
        if record["stage"] != "Application":
            completion = record.get("preops_step_state") if record["stage"] == "Pre-Ops" else record.get("step_state")
            completion = completion or {}
            for step in configured_stage.get("steps", []):
                if not step.get("enabled", True) or (step.get("mandatory") is False or step.get("required") is False) or not step.get("label"):
                    continue
                name = step["label"]
                if completion.get(name) not in ("Completed", "Verified", "Approved", "Not Applicable", "Skipped"):
                    pending_items.append({"label": "Complete " + name, "step": name,
                        "eligible_role": step.get("owner_role") or " / ".join(sorted(stage_roles(record["stage"])))})
        if active and active["status"] == "OPEN":
            pending_items.insert(0, {"label": "Reply to or cancel the open Stage Move", "tab": "Stage Move", "eligible_role": " / ".join(sorted(stage_roles(active["target_stage"])))})
        closed = record["status"] in service.CLOSED
        pending = "Case closed" if closed else record.get("sub_stage") or "Review workflow configuration"
        configured_step = next((step for step in configured_stage.get("steps", []) if step.get("label") == record.get("sub_stage")), {})
        declared_role = configured_step.get("owner_role")
        eligible_roles = [declared_role] if isinstance(declared_role, str) and declared_role else sorted(stage_roles(record["stage"]))
        if declared_role and not active:
            recipients = active_los_employees(set(eligible_roles))
        next_stage = None
        if active and active["status"] == "OPEN":
            pending = "Reply to Stage Move (or raiser/Admin may cancel)"
            next_stage = active["source_stage"]
            eligible_roles = sorted(stage_roles(active["target_stage"]))
        elif active:
            pending = "Complete re-approval and required evidence: " + pending
            next_stage = active["source_stage"]
        else:
            idx = service.rework.ORDER.index(record["stage"]) if record["stage"] in service.rework.ORDER else -1
            next_stage = service.rework.ORDER[idx+1] if 0 <= idx < len(service.rework.ORDER)-1 else "Completed"
        if not closed and not recipients and record["stage"] != "Application":
            pending += " — no eligible user; contact Admin."
        return {"stage": record["stage"], "step": record["sub_stage"], "status": record["status"],
            "pending_action": pending, "pending_items": pending_items, "eligible_roles": eligible_roles, "next_stage": next_stage if not closed else None,
            "assignee_name": record.get("assignee_name"), "no_eligible_user": not closed and not recipients and record["stage"] != "Application",
            "permissions": {"raise": not active and service.can_raise(record, user, roles), "reply": bool(active and active["status"] == "OPEN" and roles & stage_roles(active["target_stage"])),
                "cancel": bool(active and active["status"] == "OPEN" and (active["raised_by"] == user or roles & {"ADMIN", "SUPER_ADMIN"})),
                "add_issues": bool(active and active["status"] == "OPEN" and active["raised_by"] == user)},
            "active": service.public_move(active) if active else None, "moves": [service.public_move(row) for row in rows],
            "events": timeline, "history": movement,
            "tat": service.elapsed_visits(record.get("created_at"), movement, record["stage"], record["status"], service.now())}

    @router.post(path, status_code=201)
    def create(branch: int, number: str, data: CreateMove, user: int = Depends(actor_dependency)):
        return service.start_move(case_loader(branch, number, user), user, data.target_stage,
            data.issues, data.request_id, data.expected_stage, data.expected_step)

    @router.post(path+"/{move_id}/reply")
    def reply(branch: int, number: str, move_id: int, data: UpdateMove, user: int = Depends(actor_dependency)):
        return service.respond(case_loader(branch, number, user), user, move_id, data.version, data.message, "REPLIED")

    @router.post(path+"/{move_id}/cancel")
    def cancel(branch: int, number: str, move_id: int, data: UpdateMove, user: int = Depends(actor_dependency)):
        return service.respond(case_loader(branch, number, user), user, move_id, data.version, data.message, "CANCEL")

    @router.post(path+"/{move_id}/issues")
    def add(branch: int, number: str, move_id: int, data: AddIssues, user: int = Depends(actor_dependency)):
        return service.add_issues(case_loader(branch, number, user), user, move_id, data.version, data.issues)

    @router.get("/los/stage-move/notifications")
    def notifications(user: int = Depends(actor_dependency)):
        with database("los").connect() as connection:
            if not service.installed(connection):
                return {"items": []}
            n, cases = table("los", "stage_move_notifications"), table("los", "application_details")
            rows = connection.execute(select(n, cases.c.application_number, cases.c.branch_id).join(
                cases, cases.c.id == n.c.application_id).where(n.c.recipient_id == user, n.c.read_at.is_(None))
                .order_by(n.c.id.desc()).limit(100)).mappings().all()
        return {"items": [dict(r) for r in rows]}

    @router.post("/los/stage-move/notifications/{notification_id}/read")
    def mark_read(notification_id: int, user: int = Depends(actor_dependency)):
        n = table("los", "stage_move_notifications")
        with database("los").begin() as connection:
            result = connection.execute(n.update().where(n.c.id == notification_id, n.c.recipient_id == user)
                .values(read_at=service.now()))
            if not result.rowcount:
                raise HTTPException(404, "Notification not found.")
        return {"status": "READ"}

    return router
