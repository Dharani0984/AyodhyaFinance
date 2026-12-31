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
from app.modules.identity_org.services.allocation_rules import candidate_is_available, choose_allocation_member, select_stage_mapping, scope_matches, stage_role_matches


def identify(user_id: int, branch_id: int | None = None):
    users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
    from app.modules.identity_org.services.role_scope import effective_assignments_query
    branches = table("identity", "branches") if roles.c.get("access_scope") is not None else None
    query = effective_assignments_query(users, roles, assignments, branches, branch_id=branch_id).where(
        users.c.id == user_id).distinct()
    with database("identity").connect() as connection:
        rows = connection.execute(query).mappings().all()
    from app.modules.identity_org.services.module_access import request_module, role_in_module
    module = request_module.get()
    return [row for row in rows if role_in_module(row["code"], module)] if module else rows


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


def sanction_permissions(user_id: int, branch_id: int, owner_roles: set[str]) -> dict[str, bool]:
    """Resolve approved permissions only from active roles eligible for this branch and step."""
    from app.modules.identity_org.services.sanction_permissions import (
        SANCTION_PERMISSIONS, combine_sanction_permissions, effective_sanction_permissions,
    )
    assignments = [row for row in identify(user_id, branch_id)
                   if row["code"] in owner_roles | {"ADMIN"} and row["code"] != "SUPER_ADMIN"]
    if not assignments:
        return combine_sanction_permissions([])
    branches, matrix = table("identity", "branches"), table("identity", "role_permission")
    with database("identity").connect() as connection:
        if not connection.scalar(select(branches.c.id).where(
                branches.c.id == branch_id, *effective_branch_conditions(branches))):
            return combine_sanction_permissions([])
        records = connection.execute(select(matrix).where(
            matrix.c.role_id.in_({row["role_id"] for row in assignments}),
            matrix.c.permission_code.in_(SANCTION_PERMISSIONS))).mappings().all()
    configured = {}
    for row in records:
        configured.setdefault(row["role_id"], {})[row["permission_code"]] = row["is_allowed"]
    return combine_sanction_permissions(effective_sanction_permissions(row["code"],
        configured.get(row["role_id"], {})) for row in assignments)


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


def allocation_stage_team(stage_code: str, on_date=None, *, branch_id=None):
    """Return the effective, approved team mapping for a workflow stage."""
    from datetime import date as date_type
    on_date = on_date or date_type.today()
    teams, mappings = table("identity", "allocation_teams"), table("identity", "stage_team_map")
    with database("identity").connect() as connection:
        branches = table("identity", "branches")
        region = connection.scalar(select(branches.c.region).where(branches.c.id == branch_id)) if branch_id is not None else None
        rows = connection.execute(select(mappings, teams.c.team_code, teams.c.name.label("team_name"),
            teams.c.manager_user_id, teams.c.scope_type.label("team_scope_type"),
            teams.c.scope_id.label("team_scope_id")).select_from(
                mappings.join(teams, teams.c.id == mappings.c.team_id)).where(
                mappings.c.stage_code == stage_code, mappings.c.status == "ACTIVE",
                mappings.c.effective_from <= on_date,
                (mappings.c.effective_to.is_(None) | (mappings.c.effective_to >= on_date)),
                teams.c.status == "ACTIVE", teams.c.effective_from <= on_date,
                (teams.c.effective_to.is_(None) | (teams.c.effective_to >= on_date))
            ).order_by(mappings.c.effective_from.desc(), mappings.c.id.desc())).mappings().all()
    row = select_stage_mapping(rows, branch_id, region) if branch_id is not None else (rows[0] if rows else None)
    return dict(row) if row else None


def reserve_allocation_member(team_map, branch_id: int, excluded_user_ids, workload_loader,
                              reservation_writer=None, preferred_user_id=None, on_date=None, required_user_id=None):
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
        branch_row = connection.execute(select(branches.c.region).where(branches.c.id == branch_id,
            *effective_branch_conditions(branches))).first()
        if branch_row is None:
            return {"selected": None, "candidates": []}
        branch = branch_row[0]
        query = select(members, users.c.employee_code, users.c.full_name, users.c.email,
            users.c.status.label("user_status"), users.c.exit_date).select_from(
                members.join(users, users.c.id == members.c.user_id)).where(
                members.c.team_id == team_map["team_id"], members.c.status == "ACTIVE",
                members.c.effective_from <= on_date,
                or_(members.c.effective_to.is_(None), members.c.effective_to >= on_date),
                members.c.availability.in_(("ACTIVE", "LEAVE")), users.c.status == "active",
                or_(users.c.exit_date.is_(None), users.c.exit_date >= on_date))
        if not scope_matches(team_map.get("team_scope_type", "GLOBAL"), team_map.get("team_scope_id"), branch_id, branch):
            return {"selected": None, "candidates": []}
        rows = connection.execute(query.order_by(members.c.id).with_for_update()).mappings().all()
        access, roles = table("identity", "user_branch_roles"), table("identity", "roles")
        from app.modules.identity_org.services.role_scope import effective_assignments_query
        grants = effective_assignments_query(users, roles, access, branches, branch_id=branch_id)
        branch_users = {row["user_id"] for row in connection.execute(grants).mappings()
                        if stage_role_matches(team_map["stage_code"], [row["code"]])}
        eligible = []
        allowed_levels = set((team_map.get("conflict_rules") or {}).get("eligible_levels") or [])
        for row in rows:
            if required_user_id is not None and int(row["user_id"]) != int(required_user_id):
                continue
            if row["user_id"] not in branch_users or (allowed_levels and row["level"] not in allowed_levels):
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
        selected = choose_allocation_member(eligible, preferred_user_id, required_user_id)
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


def allocation_member_available(team_id: int, user_id: int, on_date=None, *, branch_id=None) -> bool:
    """Check active membership, active employee and effective leave dates."""
    from datetime import date as date_type
    on_date = on_date or date_type.today()
    members, users, teams = (table("identity", name) for name in ("team_members", "users", "allocation_teams"))
    with database("identity").connect() as connection:
        branches = table("identity", "branches")
        region = connection.scalar(select(branches.c.region).where(branches.c.id == branch_id)) if branch_id is not None else None
        rows = connection.execute(select(members, users.c.status.label("user_status"), users.c.exit_date,
            teams.c.status.label("team_status"), teams.c.effective_from.label("team_from"),
            teams.c.effective_to.label("team_to"), teams.c.scope_type.label("team_scope_type"),
            teams.c.scope_id.label("team_scope_id")).select_from(members.join(users, users.c.id == members.c.user_id)
            .join(teams, teams.c.id == members.c.team_id)).where(
                members.c.team_id == team_id, members.c.user_id == user_id)).mappings().all()
    return any(row["team_status"] == "ACTIVE" and row["team_from"] <= on_date
        and (row["team_to"] is None or row["team_to"] >= on_date)
        and (branch_id is None or scope_matches(row["team_scope_type"], row["team_scope_id"], branch_id, region))
        and candidate_is_available(row, on_date, branch_id=branch_id, region=region) for row in rows)


def effective_staff_access():
    """Index effective branch roles for allocation display, as used by the allocator."""
    from app.modules.identity_org.services.role_scope import effective_assignments_query
    users, roles, assignments, branches = (table("identity", name) for name in
        ("users", "roles", "user_branch_roles", "branches"))
    query = effective_assignments_query(users, roles, assignments, branches)
    result = {}
    with database("identity").connect() as connection:
        for row in connection.execute(query).mappings():
            result.setdefault((row["user_id"], row["branch_id"]), set()).add(row["code"])
    return result
