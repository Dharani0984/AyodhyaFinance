"""Read-only audit viewer and maker-checker inbox APIs."""
import csv
import io
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.modules.audit.repositories.audit_repository import list_pending_changes, query_events
from app.modules.audit.schemas.audit import ApprovalDecision
from app.modules.identity_org.public import has_role, identify
from app.shared.maker_checker import apply_pending_change


def create_router(actor_dependency):
    router = APIRouter(prefix="/api/audit", tags=["Audit and Approvals"])
    view_roles = {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER", "CREDIT", "QC", "ACCOUNTS"}
    checker_roles = {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER", "CREDIT", "QC", "ACCOUNTS"}

    def authorize(user, allowed):
        if not has_role(user, allowed):
            raise HTTPException(403, "Audit or approval access denied")

    def filters(user_id, module, entity, action, date_from, date_to):
        if date_to and date_from and date_to < date_from:
            raise HTTPException(422, "date_to must be on or after date_from")
        return {"user_id": user_id, "module": module, "entity": entity, "action": action,
                "date_from": datetime.combine(date_from, time.min) if date_from else None,
                "date_to": datetime.combine(date_to + timedelta(days=1), time.min) if date_to else None}

    @router.get("/events")
    def events(user_id: int | None = None, module: str | None = None, entity: str | None = None,
               action: str | None = None, date_from: date | None = None,
               date_to: date | None = None, page: int = Query(1, ge=1),
               page_size: int = Query(50, ge=1, le=200), user: int = Depends(actor_dependency)):
        authorize(user, view_roles)
        items, total = query_events(filters(user_id, module, entity, action, date_from, date_to), page, page_size)
        return {"items": items, "total": total, "page": page, "page_size": page_size}

    @router.get("/events/export.csv")
    def export_events(user_id: int | None = None, module: str | None = None, entity: str | None = None,
                      action: str | None = None, date_from: date | None = None,
                      date_to: date | None = None, user: int = Depends(actor_dependency)):
        authorize(user, view_roles)
        items, _ = query_events(filters(user_id, module, entity, action, date_from, date_to))
        output = io.StringIO()
        columns = ("actor_id", "actor_name", "actor_role", "branch_id", "occurred_at", "module", "entity",
                   "entity_id", "action", "old_value", "new_value", "ip_address", "request_id", "reason")
        writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for item in items:
            writer.writerow({key: str(item.get(key) or "") for key in columns})
        return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=ayodhya-audit.csv"})

    @router.get("/pending-changes")
    def pending_changes(module: str | None = None, entity: str | None = None,
                        entity_id: str | None = None, approval_url: str | None = None,
                        page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                        user: int = Depends(actor_dependency)):
        authorize(user, checker_roles)
        items, total = list_pending_changes({"module": module, "entity": entity,
                                             "entity_id": entity_id, "approval_url": approval_url}, page, page_size)
        return {"items": items, "total": total, "page": page, "page_size": page_size}

    @router.post("/pending-changes/{change_id}/decision")
    def decide(change_id: int, data: ApprovalDecision, request: Request, user: int = Depends(actor_dependency)):
        authorize(user, checker_roles)
        if not data.approved and not (data.reason or "").strip():
            raise HTTPException(422, "A rejection reason is required")
        from app.modules.audit.repositories.audit_repository import get_pending_change
        change = get_pending_change(change_id)
        if change and change["module"] == "identity_org" and not has_role(user, {"SUPER_ADMIN", "ADMIN"}):
            raise HTTPException(403, "An administrator must decide organisation and access changes")
        try:
            checker_roles_for_user = sorted({row["code"] for row in identify(user)})
            result = apply_pending_change(change_id, user, data.approved, data.reason,
                                          ",".join(checker_roles_for_user) or "UNKNOWN")
        except PermissionError as exc:
            raise HTTPException(409, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(409, f"No approval handler is registered for {exc.args[0]}") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return result

    return router
