"""Apply approved role, permission and employee-access changes in Identity."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.shared.db import database, table


def validate_team_branch_grant(connection, employee_id, role_id):
    """Only extend an employee's existing operational role, never introduce a higher role."""
    from app.modules.identity_org.services.allocation_rules import STAGE_BRANCH_ROLES
    roles, links = table("identity", "roles"), table("identity", "user_branch_roles")
    operational = set().union(*STAGE_BRANCH_ROLES.values()) - {"BM", "SM"}
    code = connection.scalar(select(roles.c.code).select_from(
        roles.join(links, links.c.role_id == roles.c.id)).where(
        links.c.user_id == employee_id, roles.c.id == role_id, roles.c.status == "active").limit(1))
    if code not in operational:
        raise ValueError("Select an existing active operational role held by this employee")
    return code


def apply_team_branch_grant(connection, change, checker_id, values, branch_ids):
    grant = (change["request_data"] or {}).get("grant_branch_role_id")
    if grant is None:
        return
    from app.modules.identity_org.services.identity_service import has_role
    from app.modules.identity_org.services.allocation_rules import scope_matches
    if (not has_role(change["maker_id"], {"SUPER_ADMIN"}) or
        not has_role(checker_id, {"SUPER_ADMIN", "ADMIN"}) or checker_id == change["maker_id"] or
        values["user_id"] in {checker_id, change["maker_id"]} or values["scope_type"] != "BRANCH"):
        raise PermissionError("Additional branch role access requires independent administrator approval")
    if (values["status"] != "ACTIVE" or values["effective_from"] > date.today() or
        (values.get("effective_to") and values["effective_to"] < date.today())):
        raise ValueError("Branch role access can only be granted with an effective active membership")
    validate_team_branch_grant(connection, values["user_id"], grant)
    branches, teams, links = (table("identity", name) for name in ("branches","allocation_teams","user_branch_roles"))
    team = connection.execute(select(teams).where(teams.c.id == values["team_id"])).mappings().one()
    users = table("identity", "users")
    employee = connection.execute(select(users).where(users.c.id == values["user_id"])).mappings().one()
    if (team["status"] != "ACTIVE" or team["effective_from"] > date.today() or
        (team["effective_to"] and team["effective_to"] < date.today()) or employee["status"] != "active" or
        (employee["exit_date"] and employee["exit_date"] <= date.today())):
        raise ValueError("An active effective team and employee are required")
    for branch_id in branch_ids:
        branch = connection.execute(select(branches).where(branches.c.id == branch_id)).mappings().one_or_none()
        if (not branch or branch["status"] != "active" or branch["deleted_at"] or
            not scope_matches(team["scope_type"], team["scope_id"], branch_id, branch["region"]) or
            (branch["effective_from"] and branch["effective_from"] > date.today()) or
            (branch["effective_to"] and branch["effective_to"] < date.today())):
            raise ValueError("Grant only effective branches within the approved team scope")
        link = {"user_id": values["user_id"], "role_id": grant, "branch_id": branch_id}
        if not connection.execute(select(links).filter_by(**link)).first():
            connection.execute(links.insert().values(**link))


def apply_identity_change(change, checker_id, reason):
    data = change["request_data"] or {}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("identity").begin() as connection:
        if change["entity"] == "employee_access":
            users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
            role = connection.scalar(select(roles.c.code).where(roles.c.id == data["role_id"]))
            if role == "SUPER_ADMIN":
                raise ValueError("Super Admin access cannot be changed through branch assignments")
            if not connection.scalar(select(users.c.id).where(users.c.id == data["employee_id"])) or not role:
                raise ValueError("Employee or role is no longer available")
            values = {"user_id": data["employee_id"], "branch_id": data["branch_id"], "role_id": data["role_id"]}
            if data["grant"]:
                if not connection.execute(select(assignments).filter_by(**values)).first():
                    connection.execute(assignments.insert().values(**values))
            else:
                connection.execute(assignments.delete().filter_by(**values))
        elif change["entity"] == "employee_transfer":
            from app.modules.identity_org.services.identity_service import has_role
            from app.modules.identity_org.services.branch_transfer import validate_transfer
            if not has_role(checker_id, {"SUPER_ADMIN", "ADMIN"}):
                raise PermissionError("Only an administrator can approve employee transfers")
            if checker_id == data["employee_id"]:
                raise PermissionError("Employees cannot approve their own transfer")
            old, new, manager_id = validate_transfer(connection, data)
            assignments, users = table("identity", "user_branch_roles"), table("identity", "users")
            if not connection.execute(select(assignments).filter_by(**new)).first():
                connection.execute(assignments.insert().values(**new))
            connection.execute(assignments.delete().filter_by(**old))
            connection.execute(users.update().where(users.c.id == data["employee_id"]).values(
                reporting_to_user_id=manager_id))
        elif change["entity"] == "role_permissions":
            roles, matrix = table("identity", "roles"), table("identity", "role_permission")
            role = connection.execute(select(roles).where(roles.c.id == data["role_id"])).mappings().one_or_none()
            if not role:
                raise ValueError("Role no longer exists")
            for code, allowed in data["permissions"].items():
                current = connection.execute(select(matrix).where(matrix.c.role_id == role["id"],
                    matrix.c.permission_code == code)).mappings().one_or_none()
                values = {"is_allowed": bool(allowed), "updated_by": checker_id, "updated_at": now}
                if current:
                    connection.execute(matrix.update().where(matrix.c.role_id == role["id"],
                        matrix.c.permission_code == code).values(**values))
                else:
                    connection.execute(matrix.insert().values(role_id=role["id"], permission_code=code, **values))
        elif change["entity"] == "role":
            roles = table("identity", "roles")
            operation = change["operation"]
            if operation == "CREATE":
                connection.execute(roles.insert().values(**data))
            elif operation == "UPDATE":
                if "access_scope" in data["values"]:
                    from app.modules.identity_org.services.identity_service import has_role
                    from app.modules.identity_org.services.role_scope import validate_scope
                    if checker_id == change["maker_id"] or not has_role(checker_id, {"SUPER_ADMIN", "ADMIN"}):
                        raise PermissionError("Role scope changes require a different administrator")
                    current = connection.execute(select(roles).where(
                        roles.c.id == data["id"]).with_for_update()).mappings().one_or_none()
                    if (not current or current["status"] != "active" or
                            current["access_scope"] != data.get("previous_scope")):
                        raise ValueError("Role or access scope changed; submit a new request")
                    validate_scope(current["code"], data["values"]["access_scope"])
                result = connection.execute(roles.update().where(roles.c.id == data["id"]).values(**data["values"]))
                if not result.rowcount:
                    raise ValueError("Role no longer exists")
            elif operation == "DEACTIVATE":
                result = connection.execute(roles.update().where(roles.c.id == data["id"]).values(status="inactive"))
                if not result.rowcount:
                    raise ValueError("Role no longer exists")
        elif change["entity"] == "allocation_master":
            resource = data.get("resource")
            table_name = {"team": "allocation_teams", "team_member": "team_members",
                          "stage_map": "stage_team_map"}.get(resource)
            if not table_name:
                raise ValueError("Unknown allocation master")
            target = table("identity", table_name)
            values = dict(data.get("values") or {})
            for key in ("effective_from", "effective_to", "leave_from", "leave_to"):
                if values.get(key) and isinstance(values[key], str):
                    values[key] = date.fromisoformat(values[key])
            values.update(updated_by=checker_id, updated_at=now)
            record_id = data.get("id")
            branch_ids = data.get("branch_ids")
            if branch_ids is not None:
                from app.modules.identity_org.services.allocation_rules import scope_matches
                if resource != "team_member" or record_id or values.get("scope_type") != "BRANCH":
                    raise ValueError("Invalid multi-branch membership request")
                teams, branches, users = (table("identity", key) for key in ("allocation_teams", "branches", "users"))
                team = connection.execute(select(teams).where(teams.c.id == values["team_id"]).with_for_update()).mappings().one_or_none()
                employee = connection.execute(select(users).where(users.c.id == values["user_id"])).mappings().one_or_none()
                if not team or team["status"] != "ACTIVE" or not employee or employee["status"] != "active":
                    raise ValueError("Team or employee is no longer active")
                for branch_id in branch_ids:
                    branch = connection.execute(select(branches).where(branches.c.id == branch_id)).mappings().one_or_none()
                    if not branch or branch["status"] != "active" or branch["deleted_at"] or (
                        branch["effective_from"] and branch["effective_from"] > values["effective_from"]) or (
                        branch["effective_to"] and branch["effective_to"] < values["effective_from"]) or not scope_matches(
                        team["scope_type"], team["scope_id"], branch_id, branch["region"]):
                        raise ValueError("Selected branch is no longer effective within the team scope")
                    existing = connection.execute(select(target.c.id).where(target.c.team_id == values["team_id"],
                        target.c.user_id == values["user_id"], target.c.scope_type == "BRANCH",
                        target.c.scope_id == branch_id, target.c.status == "ACTIVE",
                        (target.c.effective_to.is_(None) | (target.c.effective_to >= values["effective_from"])),
                        (target.c.effective_from <= values["effective_to"]) if values.get("effective_to") else True)).first()
                    if existing:
                        raise ValueError("An overlapping branch membership already exists; edit that membership instead")
                    connection.execute(target.insert().values(**{**values, "scope_id": branch_id, "created_by": change["maker_id"]}))
            elif record_id:
                prior = connection.execute(select(target).where(target.c.id == record_id).with_for_update()).mappings().one_or_none()
                if not prior:
                    raise ValueError("Allocation master record no longer exists")
                if resource == "team" and "name" in values:
                    original_name = (change.get("old_value") or {}).get("name")
                    if original_name is not None and prior["name"] != original_name:
                        if values["name"] != original_name:
                            raise ValueError("Team name changed since submission. Review and submit the request again")
                        # A routing-only request must not revert a later metadata edit.
                        values["name"] = prior["name"]
                if values.get("effective_from") and values["effective_from"] > prior["effective_from"]:
                    end_date = values["effective_from"] - timedelta(days=1)
                    connection.execute(target.update().where(target.c.id == record_id).values(
                        effective_to=end_date, updated_by=checker_id, updated_at=now))
                    values["created_by"] = change["maker_id"]
                    connection.execute(target.insert().values(**values))
                else:
                    result = connection.execute(target.update().where(target.c.id == record_id).values(**values))
                    if not result.rowcount:
                        raise ValueError("Allocation master record no longer exists")
            else:
                values["created_by"] = change["maker_id"]
                connection.execute(target.insert().values(**values))
            if resource == "team_member":
                apply_team_branch_grant(connection, change, checker_id, values, branch_ids or [values.get("scope_id")])
        else:
            raise ValueError(f"Unsupported identity approval entity: {change['entity']}")
