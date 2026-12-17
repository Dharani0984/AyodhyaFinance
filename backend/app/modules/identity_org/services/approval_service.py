"""Apply approved role, permission and employee-access changes in Identity."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.shared.db import database, table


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
            if record_id:
                prior = connection.execute(select(target).where(target.c.id == record_id).with_for_update()).mappings().one_or_none()
                if not prior:
                    raise ValueError("Allocation master record no longer exists")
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
        else:
            raise ValueError(f"Unsupported identity approval entity: {change['entity']}")
