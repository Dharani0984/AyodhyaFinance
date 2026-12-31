"""Authentication routes; public URLs remain compatible with the legacy app."""
from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from sqlalchemy import select

from app.modules.identity_org.schemas.auth import Login
from app.modules.identity_org.services.identity_service import authenticate, current_actor, identify, issue_session_token, permission_codes, role_codes, view_as_allowed
from app.shared.db import database, table
from app.shared.security import session_secret
from app.modules.audit.public import make_event, publish_event
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import uuid
import os

router = APIRouter(tags=["Identity"])


def session_payload(user_id):
    from app.modules.identity_org.services.module_access import request_module
    token = request_module.set(None)
    try:
        return _session_payload(user_id)
    finally:
        request_module.reset(token)


def _session_payload(user_id):
    users = table("identity", "users")
    with database("identity").connect() as connection:
        user = connection.execute(select(users.c.id, users.c.employee_code, users.c.full_name).where(users.c.id == user_id)).mappings().one()
    access = identify(user_id)
    from app.modules.identity_org.services.application_context import accessible_branches
    branch_options = accessible_branches(user_id)
    branch_ids = sorted(row["id"] for row in branch_options)
    branch_access_rows = [row for row in access if row["branch_id"] in branch_ids]
    teams, members = table("identity", "allocation_teams"), table("identity", "team_members")
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    with database("identity").connect() as connection:
        is_allocation_manager = bool(connection.scalar(select(teams.c.id).where(teams.c.manager_user_id == user_id,
            teams.c.status == "ACTIVE",teams.c.effective_from<=today,
            (teams.c.effective_to.is_(None)|(teams.c.effective_to>=today))).limit(1)) or connection.scalar(select(members.c.id).where(
                members.c.user_id == user_id, members.c.level.in_(("MANAGER", "TEAM_MANAGER")), members.c.status == "ACTIVE",
                members.c.effective_from<=today,(members.c.effective_to.is_(None)|(members.c.effective_to>=today))).limit(1)))
    from app.modules.identity_org.services.module_access import resolve_module_access
    modules = resolve_module_access(access, branch_options)
    return {
        "modules": list(modules), "module_access": modules,
        "employee_id": user["id"], "employee_code": user["employee_code"],
        "full_name": user.get("full_name") or user.get("employee_code") or f"Employee {user['id']}",
        "role_codes": sorted({row["code"] for row in access}), "permissions": permission_codes(user_id),
        "policy_admin": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER", "POLICY_APPROVER"} for row in access),
        "can_check_approvals": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER", "CREDIT", "QC", "ACCOUNTS"} for row in access),
        "can_edit_policy": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER"} for row in access),
        "can_approve_policy": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER"} for row in access),
        "stage_roles": [[row["branch_id"], row["code"]] for row in branch_access_rows],
        "review_roles": [[row["branch_id"], row["code"]] for row in branch_access_rows if row["code"] in {"CREDIT", "PRESANCTION", "SANCTION"}],
        "branches": branch_ids, "branch_options": branch_options, "access_admin": any(row["code"] in {"SUPER_ADMIN", "ADMIN"} for row in access),
        "entry_branches": sorted({row["branch_id"] for row in branch_access_rows if row["code"] in {"SM", "BM"}}),
        "preops_branches": sorted({row["branch_id"] for row in branch_access_rows if row["code"] == "PREOPS"}),
        "allocation_manager": is_allocation_manager,
    }


def _view_as_audit(actor_id, action, target_id, request):
    publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=actor_id,
        actor_name=f"Employee {actor_id}", actor_role="SUPER_ADMIN", occurred_at=datetime.now(timezone.utc).isoformat(),
        module="identity_org", entity="view_as_user", entity_id=str(target_id), action=action,
        new_value={"target_user_id": target_id}, ip_address=request.client.host if request.client else None,
        request_id=request.headers.get("x-request-id"), reason="Development/test user simulation"))


@router.post("/api/login")
def login(data: Login, response: Response, request: Request):
    try:
        user = authenticate(data.identifier, data.password)
    except HTTPException:
        publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=None, actor_name="Unknown",
            actor_role="UNKNOWN", branch_id=None, occurred_at=datetime.now(timezone.utc).isoformat(),
            module="identity_org", entity="authentication", entity_id=None, action="LOGIN_FAILED",
            new_value={"identifier": data.identifier[:3] + "***" if data.identifier else ""},
            ip_address=request.client.host if request.client else None,
            request_id=request.headers.get("x-request-id")))
        raise
    response.set_cookie(
        "ay_session", issue_session_token(user["id"]), httponly=True, samesite="strict", max_age=7200,
        secure=os.environ.get("SESSION_COOKIE_SECURE") == "1",
    )
    access = identify(user["id"])
    publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user["id"], actor_name=user.get("full_name") or user.get("employee_code") or f"Employee {user['id']}",
        actor_role=",".join(sorted({row["code"] for row in access})),
        branch_id=next(iter({row["branch_id"] for row in access}), None),
        occurred_at=datetime.now(timezone.utc).isoformat(), module="identity_org", entity="authentication",
        entity_id=str(user["id"]), action="LOGIN", ip_address=request.client.host if request.client else None,
        request_id=request.headers.get("x-request-id")))
    return session_payload(user["id"])


@router.get("/api/session")
def refresh_session(ay_session: str | None = Cookie(default=None), ay_view_as: str | None = Cookie(default=None)):
    user_id = current_actor(ay_session, ay_view_as)
    payload = session_payload(user_id)
    if ay_view_as:
        admin_id = current_actor(ay_session, None)
        payload.update(view_as=True, view_as_admin={"user_id": admin_id, "name": session_payload(admin_id)["full_name"]})
    return payload


@router.get("/api/view-as/users")
def view_as_users(request: Request, ay_session: str | None = Cookie(default=None), ay_view_as: str | None = Cookie(default=None)):
    if ay_view_as:
        raise HTTPException(403,"Exit the current user view before selecting another test account")
    from app.modules.identity_org.services.identity_service import current_actor
    admin_id = current_actor(ay_session, None)
    if not view_as_allowed():
        raise HTTPException(404, "View as user is available only in development and test")
    if "SUPER_ADMIN" not in role_codes(admin_id):
        raise HTTPException(403, "Super Admin access required")
    users = table("identity", "users")
    with database("identity").connect() as connection:
        rows = connection.execute(select(users.c.id, users.c.employee_code, users.c.full_name, users.c.email)
            .where(users.c.status == "active", users.c.email.like("%@seed.invalid"))
            .order_by(users.c.employee_code)).mappings().all()
    return {"items": [dict(row) for row in rows]}


@router.post("/api/view-as/start")
def start_view_as(data: dict, request: Request, response: Response, ay_session: str | None = Cookie(default=None),
                  ay_view_as: str | None = Cookie(default=None)):
    from datetime import timedelta
    import jwt
    from app.modules.identity_org.services.identity_service import current_actor
    if ay_view_as:
        raise HTTPException(403,"Exit the current user view before selecting another test account")
    admin_id = current_actor(ay_session, None)
    if not view_as_allowed():
        raise HTTPException(403, "View as user is disabled outside development and test")
    if "SUPER_ADMIN" not in role_codes(admin_id):
        raise HTTPException(403, "Super Admin access required")
    target_id = int(data.get("user_id") or 0)
    users = table("identity", "users")
    with database("identity").connect() as connection:
        target = connection.execute(select(users.c.id, users.c.employee_code, users.c.email, users.c.status)
            .where(users.c.id == target_id)).mappings().one_or_none()
    if not target or target["status"] != "active" or not (target["email"] or "").endswith("@seed.invalid"):
        raise HTTPException(422, "Choose an active seeded development/test user")
    expires = datetime.now(timezone.utc) + timedelta(hours=2)
    token = jwt.encode({"admin": admin_id, "sub": str(target_id), "exp": expires}, session_secret(), algorithm="HS256")
    response.set_cookie("ay_view_as", token, httponly=True, samesite="strict", max_age=7200,
        secure=__import__("os").environ.get("SESSION_COOKIE_SECURE") == "1")
    _view_as_audit(admin_id, "VIEW_AS_STARTED", target_id, request)
    return {**session_payload(target_id), "view_as": True,
        "view_as_admin": {"user_id": admin_id, "name": session_payload(admin_id)["full_name"]}}


@router.post("/api/view-as/exit")
def exit_view_as(request: Request, response: Response, ay_session: str | None = Cookie(default=None),
                 ay_view_as: str | None = Cookie(default=None)):
    import jwt
    from app.modules.identity_org.services.identity_service import current_actor
    if not ay_session or not ay_view_as:
        raise HTTPException(409, "No user simulation is active")
    admin_id = current_actor(ay_session, None)
    claims = jwt.decode(ay_view_as, session_secret(), algorithms=["HS256"], options={"require": ["exp", "sub", "admin"]})
    if int(claims["admin"]) != admin_id or "SUPER_ADMIN" not in role_codes(admin_id):
        raise HTTPException(403, "View as session is not authorized")
    target_id = int(claims["sub"])
    response.delete_cookie("ay_view_as")
    _view_as_audit(admin_id, "VIEW_AS_ENDED", target_id, request)
    return session_payload(admin_id)


@router.post("/api/logout")
def logout(response: Response, request: Request, ay_session: str | None = Cookie(default=None)):
    actor_id = None
    if ay_session:
        try:
            import jwt
            from app.shared.security import session_secret
            actor_id = int(jwt.decode(ay_session, session_secret(), algorithms=["HS256"], options={"require": ["exp", "sub"]})["sub"])
        except Exception:
            actor_id = None
    publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=actor_id,
        actor_name=f"Employee {actor_id}" if actor_id is not None else "Unknown", actor_role="UNKNOWN",
        occurred_at=datetime.now(timezone.utc).isoformat(), module="identity_org", entity="authentication",
        entity_id=str(actor_id) if actor_id is not None else None, action="LOGOUT",
        ip_address=request.client.host if request.client else None, request_id=request.headers.get("x-request-id")))
    response.delete_cookie("ay_session")
    response.delete_cookie("ay_view_as")
    return {"signed_out": True}
