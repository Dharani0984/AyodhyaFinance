"""Validate a branch-role transfer independently at request and approval time."""
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.modules.identity_org.services.identity_service import effective_branch_conditions
from app.shared.db import table


def validate_transfer(connection, data):
    users, roles, assignments, branches = (table("identity", key) for key in
        ("users", "roles", "user_branch_roles", "branches"))
    employee_id, role_id = data["employee_id"], data["role_id"]
    source, destination = data["from_branch_id"], data["to_branch_id"]
    if source == destination:
        raise ValueError("Choose a different destination branch")
    employee = connection.execute(select(users).where(users.c.id == employee_id).with_for_update()).mappings().one_or_none()
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    if not employee or employee["status"] != "active" or (employee["exit_date"] and employee["exit_date"] <= today):
        raise ValueError("Choose an active employee")
    role = connection.scalar(select(roles.c.code).where(roles.c.id == role_id, roles.c.status == "active"))
    if role not in {"SM", "BM"}:
        raise ValueError("Branch transfer currently supports Sales Manager and Branch Manager roles only")
    if not connection.scalar(select(branches.c.id).where(
            branches.c.id == destination, *effective_branch_conditions(branches))):
        raise ValueError("Destination branch must be active and effective")
    old = {"user_id": employee_id, "branch_id": source, "role_id": role_id}
    if not connection.execute(select(assignments).filter_by(**old).with_for_update()).first():
        raise ValueError("The original branch role no longer exists. Refresh employee access.")
    new = {**old, "branch_id": destination}
    manager_id = data.get("reporting_to_user_id")
    if role == "SM":
        manager = connection.execute(select(users.c.id).select_from(
            assignments.join(users, users.c.id == assignments.c.user_id)
            .join(roles, roles.c.id == assignments.c.role_id)).where(
                users.c.id == manager_id, users.c.id != employee_id, users.c.status == "active",
                assignments.c.branch_id == destination, roles.c.code == "BM", roles.c.status == "active",
                (users.c.exit_date.is_(None) | (users.c.exit_date > today)))).first()
        if not manager:
            raise ValueError("Choose an active Branch Manager in the destination branch")
    else:
        manager_id = None
        if connection.scalar(select(users.c.id).where(users.c.reporting_to_user_id == employee_id,
                users.c.status == "active").limit(1)):
            raise ValueError("Reassign employees reporting to this BM before transferring")
    # Keep LOS-owned cases in their original branch; never silently move or orphan them.
    from app.modules.los.public import open_branch_employee_cases
    pending = open_branch_employee_cases(employee_id, source)
    if pending:
        raise ValueError("Reassign open cases in the original branch first: " + ", ".join(pending[:10]))
    members, teams = table("identity", "team_members"), table("identity", "allocation_teams")
    if connection.scalar(select(members.c.id).where(members.c.user_id == employee_id,
            members.c.scope_type == "BRANCH", members.c.scope_id == source, members.c.status == "ACTIVE",
            (members.c.effective_to.is_(None) | (members.c.effective_to >= today))).limit(1)) or connection.scalar(
            select(teams.c.id).where(teams.c.manager_user_id == employee_id, teams.c.scope_type == "BRANCH",
                teams.c.scope_id == source, teams.c.status == "ACTIVE",
                (teams.c.effective_to.is_(None) | (teams.c.effective_to >= today))).limit(1)):
        raise ValueError("Move or end the employee's original branch team membership/manager assignment in Teams first")
    return old, new, manager_id
