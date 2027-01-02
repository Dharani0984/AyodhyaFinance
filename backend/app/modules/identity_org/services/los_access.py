"""LOS visibility is global for operational roles; organisational grants stay scoped."""
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select

from app.shared.db import database, table
from app.modules.identity_org.services.identity_service import identify, branch_access, effective_branch_conditions

PREOPS_ROLES = {"PREOPS", "OPS", "PRE_OPS", "PREOPS_OFFICER", "PRE_OPS_OFFICER", "PREOPS_OFFER"}
CREDIT_ROLES = {"CREDIT", "CREDIT_ANALYST", "CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER", "PRESANCTION"}
POSTOPS_ROLES = {"SANCTION", "POSTOPS", "POST_OPS", "QC", "DISBURSEMENT"}
GLOBAL_LOS_ROLES = PREOPS_ROLES | CREDIT_ROLES | POSTOPS_ROLES
STAGE_GROUPS = {
    "Application": PREOPS_ROLES, "Pre-Ops": PREOPS_ROLES,
    "Credit": CREDIT_ROLES, "Pre-Sanction": CREDIT_ROLES,
    "Sanction": POSTOPS_ROLES, "Post-Ops": POSTOPS_ROLES, "QC": POSTOPS_ROLES,
    "Disbursal": POSTOPS_ROLES, "Disbursement": POSTOPS_ROLES,
}
ROLE_ALIASES = {**{role: "PREOPS" for role in PREOPS_ROLES}, "POST_OPS": "POSTOPS"}


def normalized_roles(roles):
    return set(roles) | {ROLE_ALIASES.get(role, role) for role in roles}


def los_role_codes(user_id, branch_id=None):
    scoped = {row["code"] for row in identify(user_id, branch_id)}
    global_roles = {row["code"] for row in identify(user_id)} & (GLOBAL_LOS_ROLES | {"SUPER_ADMIN"})
    return normalized_roles(scoped | global_roles)


def los_branch_access(user_id, branch_id, allowed=None):
    """Use only for case operations, never identity/master administration or Sales sourcing."""
    rows = [row for row in identify(user_id) if row["code"] in GLOBAL_LOS_ROLES]
    for row in rows:
        roles = normalized_roles({row["code"]})
        if allowed is None or roles.intersection(allowed):
            branches = table("identity", "branches")
            with database("identity").connect() as connection:
                branch = connection.scalar(select(branches.c.id).where(
                    branches.c.id == branch_id, *effective_branch_conditions(branches)))
            if branch is None:
                raise HTTPException(403, "Branch is inactive or outside its effective dates")
            return dict(row) | {"code": ROLE_ALIASES.get(row["code"], row["code"])}
    return branch_access(user_id, branch_id, allowed)


def active_los_employees(roles):
    """All active employees with a matching role, deduplicated across branches."""
    users, role_table, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
    with database("identity").connect() as connection:
        rows = connection.execute(select(users.c.id, users.c.full_name, role_table.c.code).select_from(
            assignments.join(users, users.c.id == assignments.c.user_id)
            .join(role_table, role_table.c.id == assignments.c.role_id)).where(
                users.c.status == "active", role_table.c.status == "active", role_table.c.code.in_(roles),
                users.c.exit_date.is_(None) | (users.c.exit_date >= date.today()))).mappings().all()
    return {row["id"]: row["full_name"] for row in rows}


def stage_roles(stage):
    return STAGE_GROUPS.get(stage, set())


def can_view_los_stage(roles, stage, *, local_roles=(), extra_stages=()):
    if set(roles) & {"SUPER_ADMIN", "ADMIN"} or set(local_roles) & {"SM", "BM"}:
        return True
    return bool(set(roles) & set().union(*(stage_roles(item) for item in (stage, *extra_stages))))
