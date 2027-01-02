"""Read-only application context helpers owned by identity_org."""
from datetime import date
from sqlalchemy import select

from app.shared.db import database, table


def accessible_branches(user_id: int):
    from app.modules.identity_org.services.identity_service import identify, effective_branch_conditions
    access = identify(user_id)
    if not access:
        return []
    branches = table("identity", "branches")
    query = select(branches.c.id, branches.c.name, branches.c.branch_code).where(
        *effective_branch_conditions(branches))
    from app.modules.identity_org.services.los_access import GLOBAL_LOS_ROLES
    if not any(row["code"] in GLOBAL_LOS_ROLES | {"SUPER_ADMIN"} for row in access):
        query = query.where(branches.c.id.in_({row["branch_id"] for row in access}))
    with database("identity").connect() as connection:
        rows = connection.execute(query.order_by(branches.c.name)).mappings().all()
    return [dict(row) for row in rows]


def branch_sourcing_employees(user_id: int, branch_id: int):
    from app.modules.identity_org.services.identity_service import branch_access
    branch_access(user_id, branch_id)
    users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
    query = select(users.c.id, users.c.employee_code, users.c.full_name, users.c.status, users.c.mobile, users.c.email,
                   roles.c.code.label("role_code"), roles.c.display_name.label("role_name"),
                   assignments.c.branch_id).select_from(
        assignments.join(users, users.c.id == assignments.c.user_id)
        .join(roles, roles.c.id == assignments.c.role_id)
    ).where(assignments.c.branch_id == branch_id, users.c.status == "active",
            roles.c.status == "active", roles.c.code.in_({"SM", "BM"}),
            (users.c.exit_date.is_(None) | (users.c.exit_date >= date.today())))
    with database("identity").connect() as connection:
        rows = connection.execute(query.order_by(roles.c.code, users.c.full_name)).mappings().all()
    return [dict(row) for row in rows]


def branch_employees_by_roles(user_id: int, branch_id: int, role_codes):
    """Return active employees assigned to a branch in the requested roles."""
    from app.modules.identity_org.services.identity_service import branch_access
    branch_access(user_id, branch_id)
    users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
    query = select(users.c.id, users.c.employee_code, users.c.full_name,
                   roles.c.code.label("role_code"), roles.c.display_name.label("role_name"),
                   assignments.c.branch_id).select_from(
        assignments.join(users, users.c.id == assignments.c.user_id)
        .join(roles, roles.c.id == assignments.c.role_id)
    ).where(assignments.c.branch_id == branch_id, users.c.status == "active",
            roles.c.status == "active", roles.c.code.in_({str(item).upper() for item in role_codes}),
            (users.c.exit_date.is_(None) | (users.c.exit_date >= date.today())))
    with database("identity").connect() as connection:
        rows = connection.execute(query.order_by(roles.c.code, users.c.full_name)).mappings().all()
    return [dict(row) for row in rows]


def credit_allocation_candidates(user_id: int, branch_id: int, role_codes, scope="BRANCH"):
    """Find active credit staff in branch or same-region assignments when available."""
    from app.modules.identity_org.services.los_access import los_branch_access
    los_branch_access(user_id, branch_id)
    users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
    branches = table("identity", "branches")
    scope_column = branches.c.get("region")
    selected_scope = str(scope).upper()
    with database("identity").connect() as connection:
        region_name = connection.scalar(select(scope_column).where(branches.c.id == branch_id)) if selected_scope == "REGION" and scope_column is not None else None
        query = select(users.c.id, users.c.employee_code, users.c.full_name,
                       roles.c.code.label("role_code"), roles.c.display_name.label("role_name"),
                       assignments.c.branch_id).select_from(
            assignments.join(users, users.c.id == assignments.c.user_id)
            .join(roles, roles.c.id == assignments.c.role_id)
        ).where(users.c.status == "active", roles.c.status == "active",
                roles.c.code.in_({str(item).upper() for item in role_codes}),
                (users.c.exit_date.is_(None) | (users.c.exit_date >= date.today())))
        if selected_scope == "REGION" and region_name and scope_column is not None:
            query = query.join(branches, branches.c.id == assignments.c.branch_id).where(scope_column == region_name)
        else:
            query = query.where(assignments.c.branch_id == branch_id)
        rows = connection.execute(query.distinct().order_by(roles.c.code, users.c.full_name)).mappings().all()
    return [dict(row) for row in rows]


def branch_snapshot(user_id: int, branch_id: int):
    branches = table("identity", "branches")
    from app.modules.identity_org.services.los_access import los_branch_access
    los_branch_access(user_id, branch_id)
    with database("identity").connect() as connection:
        row = connection.execute(select(branches.c.id, branches.c.name, branches.c.branch_code)
            .where(branches.c.id == branch_id, branches.c.status == "active",
                   branches.c.deleted_at.is_(None))).mappings().one_or_none()
    return dict(row) if row else None


def employee_snapshot(user_id: int, branch_id: int, employee_id: int):
    rows = branch_sourcing_employees(user_id, branch_id)
    return next((row for row in rows if row["id"] == employee_id), None)


def employee_brief(user_id: int, branch_id: int, employee_id: int):
    """Return the display identity for a case actor after branch access is checked."""
    from app.modules.identity_org.services.los_access import los_branch_access
    los_branch_access(user_id, branch_id)
    users = table("identity", "users")
    with database("identity").connect() as connection:
        row = connection.execute(select(users.c.id, users.c.employee_code, users.c.full_name)
            .where(users.c.id == employee_id)).mappings().one_or_none()
    return dict(row) if row else None
