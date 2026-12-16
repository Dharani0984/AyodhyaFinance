"""Authentication and authorization operations exposed by identity_org.public."""
from datetime import datetime
from zoneinfo import ZoneInfo

import hmac
import jwt
from fastapi import Cookie, HTTPException
from sqlalchemy import select

from app.shared.db import database, table
from app.shared.security import password_hash, session_secret
from app.modules.identity_org.repositories.identity_repository import deactivate_user
from app.modules.identity_org.services.allocation_rules import candidate_is_available, choose_allocation_member


def identify(user_id: int, branch_id: int | None = None):
    users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
    source = assignments.join(roles, assignments.c.role_id == roles.c.id).join(
        users, assignments.c.user_id == users.c.id
    )
    query = select(assignments, roles.c.code).select_from(source).where(
        users.c.id == user_id, users.c.status == "active", roles.c.status == "active"
    )
    if branch_id is not None:
        query = query.where(assignments.c.branch_id == branch_id)
    with database("identity").connect() as connection:
        return connection.execute(query).mappings().all()


def role_codes(user_id: int, branch_id: int | None = None) -> set[str]:
    return {row["code"] for row in identify(user_id, branch_id)}


def permission_codes(user_id: int) -> list[str]:
    """Return the union of active, granted RBAC permissions for this employee."""
    access = identify(user_id)
    if any(row["code"] == "SUPER_ADMIN" for row in access):
        return ["*"]
    role_ids = sorted({row["role_id"] for row in access})
    if not role_ids:
        return []
    permissions = table("identity", "role_permission")
    with database("identity").connect() as connection:
        return sorted(set(connection.execute(select(permissions.c.permission_code).where(
            permissions.c.role_id.in_(role_ids), permissions.c.is_allowed.is_(True)
        )).scalars().all()))


def has_role(user_id: int, allowed: set[str], branch_id: int | None = None) -> bool:
    return bool(role_codes(user_id, branch_id).intersection(allowed))


def authenticate(identifier: str, password: str):
    users = table("identity", "users")
    key = identifier.strip()
    with database("identity").connect() as connection:
        user = connection.execute(select(users).where(
            (users.c.employee_code == key.upper()) | (users.c.email == key.lower()) | (users.c.mobile == key)
        )).mappings().one_or_none()
    if user and user.get("exit_date") and user["exit_date"] <= datetime.now(ZoneInfo("Asia/Kolkata")).date():
        deactivate_user(user["id"])
        raise HTTPException(401, "Employee exit date has passed; login is deactivated")
    stored = user["password_hash"] if user else password_hash("invalid", "00" * 16)
    valid = hmac.compare_digest(stored, password_hash(password, stored.split(":")[0]))
    if not user or not valid or user["status"] != "active":
        raise HTTPException(401, "Invalid credentials")
    return user


def issue_session_token(user_id: int) -> str:
    from datetime import timedelta, timezone
    expires = datetime.now(timezone.utc) + timedelta(hours=2)
    return jwt.encode({"sub": str(user_id), "exp": expires}, session_secret(), algorithm="HS256")


def view_as_allowed(environment=None):
    import os
    return str(environment if environment is not None else os.getenv("ENVIRONMENT", "production")).strip().lower() in {"development", "dev", "test"}


def current_actor(ay_session: str | None = Cookie(default=None), ay_view_as: str | None = Cookie(default=None)) -> int:
    if not ay_session:
        raise HTTPException(401, "Sign in required")
    try:
        user_id = int(jwt.decode(ay_session, session_secret(), algorithms=["HS256"], options={
            "require": ["exp", "sub"]
        })["sub"])
        users = table("identity", "users")
        with database("identity").begin() as connection:
            user = connection.execute(select(users.c.status, users.c.exit_date).where(
                users.c.id == user_id
            )).mappings().one_or_none()
            if not user or user["status"] != "active":
                raise HTTPException(401, "Employee account is inactive")
            if user["exit_date"] and user["exit_date"] <= datetime.now(ZoneInfo("Asia/Kolkata")).date():
                connection.execute(users.update().where(users.c.id == user_id).values(status="inactive"))
                raise HTTPException(401, "Employee exit date has passed; login is deactivated")
        if ay_view_as:
            if not view_as_allowed():
                raise HTTPException(403, "View as user is disabled outside development and test")
            claims = jwt.decode(ay_view_as, session_secret(), algorithms=["HS256"], options={"require": ["exp", "sub", "admin"]})
            if int(claims["admin"]) != user_id or not has_role(user_id, {"SUPER_ADMIN"}):
                raise HTTPException(403, "View as session is not authorized")
            target_id = int(claims["sub"])
            target = users
            with database("identity").connect() as connection:
                target_status = connection.scalar(select(target.c.status).where(target.c.id == target_id))
            if target_status != "active":
                raise HTTPException(401, "The selected test user is no longer active")
            return target_id
        return user_id
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(401, "Session invalid")


def effective_branch_conditions(branches):
    """Match the branch availability rule used by every branch-scoped request."""
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    return (branches.c.status == "active", branches.c.deleted_at.is_(None),
            (branches.c.effective_from.is_(None) | (branches.c.effective_from <= today)),
            (branches.c.effective_to.is_(None) | (branches.c.effective_to >= today)))


def branch_access(user_id: int, branch_id: int, allowed: set[str] | None = None):
    branches = table("identity", "branches")
    with database("identity").connect() as connection:
        branch = connection.execute(select(branches).where(
            branches.c.id == branch_id, *effective_branch_conditions(branches))).mappings().one_or_none()
    if branch is None:
        raise HTTPException(403, "Branch is inactive or outside its effective dates")
    global_super_admin = next(
        (assignment for assignment in identify(user_id) if assignment["code"] == "SUPER_ADMIN"), None
    )
    if global_super_admin and (allowed is None or "SUPER_ADMIN" in allowed):
        return global_super_admin
    for assignment in identify(user_id, branch_id):
        if allowed is None or assignment["code"] in allowed:
            return assignment
    raise HTTPException(403, "Branch or action access denied")


def require_super_admin(user_id: int):
    if not has_role(user_id, {"SUPER_ADMIN"}):
        raise HTTPException(403, "Super Admin access required")


def require_master_role(user_id: int, allowed: set[str]):
    if not has_role(user_id, allowed):
        raise HTTPException(403, "Product master access denied")


def allocation_stage_team(stage_code: str, on_date=None):
    """Return the effective, approved team mapping for a workflow stage."""
    from datetime import date as date_type
    on_date = on_date or date_type.today()
    teams, mappings = table("identity", "allocation_teams"), table("identity", "stage_team_map")
    with database("identity").connect() as connection:
        row = connection.execute(select(mappings, teams.c.team_code, teams.c.name.label("team_name"),
            teams.c.manager_user_id, teams.c.scope_type.label("team_scope_type"),
            teams.c.scope_id.label("team_scope_id")).select_from(
                mappings.join(teams, teams.c.id == mappings.c.team_id)).where(
                mappings.c.stage_code == stage_code, mappings.c.status == "ACTIVE",
                mappings.c.effective_from <= on_date,
                (mappings.c.effective_to.is_(None) | (mappings.c.effective_to >= on_date)),
                teams.c.status == "ACTIVE", teams.c.effective_from <= on_date,
                (teams.c.effective_to.is_(None) | (teams.c.effective_to >= on_date))
            ).order_by(mappings.c.effective_from.desc(), mappings.c.id.desc()).limit(1)).mappings().one_or_none()
    return dict(row) if row else None


def reserve_allocation_member(team_map, branch_id: int, excluded_user_ids, workload_loader,
                              reservation_writer=None, preferred_user_id=None, on_date=None):
    """Lock eligible team members, pick the least-loaded within cap, and stamp last assignment.

    ``workload_loader`` is supplied by LOS through the public boundary so identity
    can hold its team-member locks while LOS counts open case assignments.
    """
    from datetime import date as date_type, timezone
    from decimal import Decimal
    from sqlalchemy import or_
    on_date = on_date or date_type.today()
    excluded = {int(value) for value in (excluded_user_ids or ()) if value is not None}
    teams, members, users, branches = (table("identity", name) for name in
        ("allocation_teams", "team_members", "users", "branches"))
    stamp = datetime.now().astimezone(timezone.utc).replace(tzinfo=None)
    with database("identity").begin() as connection:
        branch = connection.execute(select(branches.c.region).where(branches.c.id == branch_id)).scalar_one_or_none()
        query = select(members, users.c.employee_code, users.c.full_name, users.c.email,
            users.c.status.label("user_status"), users.c.exit_date).select_from(
                members.join(users, users.c.id == members.c.user_id)).where(
                members.c.team_id == team_map["team_id"], members.c.status == "ACTIVE",
                members.c.effective_from <= on_date,
                or_(members.c.effective_to.is_(None), members.c.effective_to >= on_date),
                members.c.availability.in_(("ACTIVE", "LEAVE")), users.c.status == "active",
                or_(users.c.exit_date.is_(None), users.c.exit_date >= on_date))
        if team_map.get("team_scope_type") == "BRANCH" and int(team_map.get("team_scope_id") or 0) != int(branch_id):
            return {"selected": None, "candidates": []}
        if team_map.get("team_scope_type") == "REGION" and str(team_map.get("team_scope_id")) != str(branch):
            return {"selected": None, "candidates": []}
        rows = connection.execute(query.order_by(members.c.id).with_for_update()).mappings().all()
        eligible = []
        allowed_levels = set((team_map.get("conflict_rules") or {}).get("eligible_levels") or [])
        for row in rows:
            if allowed_levels and row["level"] not in allowed_levels:
                continue
            candidate = dict(row)
            if not candidate_is_available(candidate, on_date, excluded, branch_id, branch):
                continue
            eligible.append(candidate)
        loads = workload_loader([int(row["user_id"]) for row in eligible]) if eligible else {}
        for candidate in eligible:
            load = Decimal(str(loads.get(candidate["user_id"], 0)))
            candidate["weighted_open_cases"] = float(load)
            candidate["eligible"] = load < Decimal(str(candidate["capacity_cap"]))
        selected = choose_allocation_member(eligible, preferred_user_id)
        if selected:
            if reservation_writer:
                reservation_writer(selected)
            connection.execute(members.update().where(members.c.id == selected["id"])
                .values(last_assignment_at=stamp))
            selected["last_assignment_at"] = stamp
        return {"selected": selected, "candidates": eligible}


def allocation_stage_weights(on_date=None):
    """Return effective stage weights for workload calculations."""
    from datetime import date as date_type
    on_date = on_date or date_type.today()
    mappings = table("identity", "stage_team_map")
    with database("identity").connect() as connection:
        rows = connection.execute(select(mappings.c.stage_code, mappings.c.weight).where(
            mappings.c.status == "ACTIVE", mappings.c.effective_from <= on_date,
            (mappings.c.effective_to.is_(None) | (mappings.c.effective_to >= on_date))
        )).all()
    result = {}
    for stage_code, weight in rows:
        result[stage_code] = float(weight)
    return result


def allocation_member_available(team_id: int, user_id: int, on_date=None) -> bool:
    """Check active membership, active employee and effective leave dates."""
    from datetime import date as date_type
    on_date = on_date or date_type.today()
    members, users, teams = (table("identity", name) for name in ("team_members", "users", "allocation_teams"))
    with database("identity").connect() as connection:
        row = connection.execute(select(members.c.availability, members.c.leave_from, members.c.leave_to,
            users.c.status.label("user_status"), users.c.exit_date, members.c.status.label("member_status"),
            members.c.effective_from, members.c.effective_to, teams.c.status.label("team_status"),
            teams.c.effective_from.label("team_from"), teams.c.effective_to.label("team_to")
        ).select_from(members.join(users, users.c.id == members.c.user_id)
            .join(teams, teams.c.id == members.c.team_id)).where(
                members.c.team_id == team_id, members.c.user_id == user_id
            ).order_by(members.c.effective_from.desc(), members.c.id.desc()).limit(1)).mappings().one_or_none()
    if not row or row["member_status"] != "ACTIVE" or row["availability"] == "INACTIVE" or row["user_status"] != "active" or row["team_status"] != "ACTIVE":
        return False
    if row["effective_from"] > on_date or row["effective_to"] and row["effective_to"] < on_date:
        return False
    if row["team_from"] > on_date or row["team_to"] and row["team_to"] < on_date:
        return False
    if row["exit_date"] and row["exit_date"] < on_date:
        return False
    return not (row["leave_from"] and row["leave_from"] <= on_date and
        (row["leave_to"] is None or row["leave_to"] >= on_date))
