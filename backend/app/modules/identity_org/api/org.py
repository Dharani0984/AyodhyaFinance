"""Admin APIs for roles, permissions, employee and branch masters, and Excel imports."""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
import io
import re
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select

from app.modules.identity_org.events.branch_events import (
    BRANCH_CHANGED, BRANCH_CHANGED_VERSION, BranchChangedV1,
)
from app.shared.events.bus import event_bus
from app.shared.maker_checker import request_change
from app.modules.identity_org.services.sanction_permissions import SANCTION_PERMISSIONS, effective_sanction_permissions
from app.modules.audit.public import list_events
from app.modules.audit.public import make_event, publish_event


def create_org_router(database, table, actor_dependency, identify, password_hash):
    router = APIRouter(prefix="/api/org", tags=["Organization Masters"])
    today = lambda: datetime.now(ZoneInfo("Asia/Kolkata")).date()
    now = lambda: datetime.now(timezone.utc).replace(tzinfo=None)

    def role_codes(user_id, branch_id=None):
        return {row["code"] for row in identify(user_id, branch_id)}

    def has_permission(user_id, permission):
        codes = role_codes(user_id)
        if "SUPER_ADMIN" in codes:
            return True
        roles, assignments, matrix, branches = (table("identity", name) for name in
            ("roles", "user_branch_roles", "role_permission", "branches"))
        from app.modules.identity_org.services.identity_service import effective_branch_conditions
        query = select(matrix.c.is_allowed).select_from(
            assignments.join(roles, roles.c.id == assignments.c.role_id).join(matrix, matrix.c.role_id == roles.c.id)
            .join(branches, branches.c.id == assignments.c.branch_id)
        ).where(assignments.c.user_id == user_id, roles.c.status == "active", *effective_branch_conditions(branches),
                matrix.c.permission_code == permission, matrix.c.is_allowed.is_(True))
        with database("identity").connect() as connection:
            return bool(connection.scalar(query))

    def require_permission(user_id, permission):
        if not has_permission(user_id, permission):
            raise HTTPException(403, f"Permission required: {permission}")

    def maker_context(user_id):
        users = table("identity", "users")
        with database("identity").connect() as connection:
            name = connection.scalar(select(users.c.full_name).where(users.c.id == user_id))
        roles = sorted(role_codes(user_id))
        return name or f"Employee {user_id}", ",".join(roles) or "UNKNOWN"

    def audit_change(user_id, entity, entity_id, action, branch_id=None, old_value=None, new_value=None, reason=None):
        name, roles = maker_context(user_id)
        publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user_id, actor_name=name,
            actor_role=roles, branch_id=branch_id, occurred_at=datetime.now(timezone.utc).isoformat(),
            module="identity_org", entity=entity, entity_id=str(entity_id), action=action,
            old_value=old_value, new_value=new_value, reason=reason))

    def branch_assignment(user_id, branch_id):
        if "SUPER_ADMIN" in role_codes(user_id):
            return
        if not identify(user_id, branch_id):
            raise HTTPException(403, "Branch access denied")

    def synchronize_branch(branch_id, branch_code, name, status):
        event_bus.publish(BRANCH_CHANGED, BRANCH_CHANGED_VERSION, BranchChangedV1(
            branch_id=branch_id, branch_code=branch_code, name=name, status=status,
        ))

    def branch_payload(row):
        return {key: row[key] for key in row.keys()}

    def active_branch(branch_id, connection=None):
        branches = table("identity", "branches")
        own = connection is None
        ctx = database("identity").connect() if own else None
        conn = ctx or connection
        try:
            row = conn.execute(select(branches).where(branches.c.id == branch_id)).mappings().one_or_none()
        finally:
            if ctx:
                ctx.close()
        if row is None or row["deleted_at"] is not None or row["status"] != "active":
            return None
        today_value = today()
        if row["effective_from"] and row["effective_from"] > today_value:
            return None
        if row["effective_to"] and row["effective_to"] < today_value:
            return None
        return row

    @router.get("/branches")
    def list_branches(user: int = Depends(actor_dependency), include_inactive: bool = False):
        require_permission(user, "org.branch.read")
        branches = table("identity", "branches")
        query = select(branches).where(branches.c.deleted_at.is_(None)).order_by(branches.c.name)
        if "SUPER_ADMIN" not in role_codes(user) and not has_permission(user, "org.branch.manage"):
            query = query.where(branches.c.id.in_({row["branch_id"] for row in identify(user)}))
        with database("identity").connect() as connection:
            rows = connection.execute(query).mappings().all()
        today_value = today()
        def effective(row):
            return (row["status"] == "active" and
                    (row["effective_from"] is None or row["effective_from"] <= today_value) and
                    (row["effective_to"] is None or row["effective_to"] >= today_value))
        include_all = include_inactive and has_permission(user, "org.branch.manage")
        return {"items": [{**branch_payload(row), "is_effective": effective(row)}
                          for row in rows if effective(row) or include_all]}

    class BranchInput(BaseModel):
        branch_code: str = Field(min_length=2, max_length=32, pattern="^[A-Z0-9_-]+$")
        name: str = Field(min_length=2, max_length=120)
        region: str | None = Field(default=None, max_length=100)
        cluster: str | None = Field(default=None, max_length=100)
        effective_from: date = Field(default_factory=date.today)
        effective_to: date | None = None
        status: str = Field(default="active", pattern="^(active|inactive)$")

    @router.post("/branches", status_code=201)
    def create_branch(data: BranchInput, user: int = Depends(actor_dependency)):
        require_permission(user, "org.branch.manage")
        if data.effective_to and data.effective_to < data.effective_from:
            raise HTTPException(422, "Branch effective-to must be on or after effective-from")
        target = table("identity", "branches")
        stamp = now()
        try:
            with database("identity").begin() as connection:
                result = connection.execute(target.insert().values(**data.model_dump(), created_at=stamp, updated_at=stamp))
                row = connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one()
            synchronize_branch(row["id"], row["branch_code"], row["name"], row["status"])
            audit_change(user, "branch", row["id"], "CREATE", row["id"], None, branch_payload(row))
        except Exception as exc:
            if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
                raise HTTPException(409, "Branch code already exists") from exc
            raise
        return branch_payload(row)

    @router.put("/branches/{branch_id}")
    def update_branch(branch_id: int, data: BranchInput, user: int = Depends(actor_dependency)):
        require_permission(user, "org.branch.manage")
        if data.effective_to and data.effective_to < data.effective_from:
            raise HTTPException(422, "Branch effective-to must be on or after effective-from")
        branches = table("identity", "branches")
        with database("identity").begin() as connection:
            result = connection.execute(branches.update().where(branches.c.id == branch_id).values(
                **data.model_dump(), deleted_at=None if data.status == "active" else branches.c.deleted_at,
                updated_at=now()))
            if result.rowcount != 1:
                raise HTTPException(404, "Branch not found")
            row = connection.execute(select(branches).where(branches.c.id == branch_id)).mappings().one()
        synchronize_branch(branch_id, row["branch_code"], row["name"], row["status"])
        audit_change(user, "branch", branch_id, "UPDATE", branch_id, None, branch_payload(row))
        return branch_payload(row)

    @router.delete("/branches/{branch_id}")
    def delete_branch(branch_id: int, user: int = Depends(actor_dependency)):
        require_permission(user, "org.branch.manage")
        branches = table("identity", "branches")
        with database("identity").begin() as connection:
            result = connection.execute(branches.update().where(branches.c.id == branch_id,
                branches.c.deleted_at.is_(None)).values(status="inactive", deleted_at=now(), updated_at=now()))
            if result.rowcount != 1:
                raise HTTPException(404, "Active branch not found")
            row = connection.execute(select(branches).where(branches.c.id == branch_id)).mappings().one()
        synchronize_branch(branch_id, row["branch_code"], row["name"], "inactive")
        audit_change(user, "branch", branch_id, "DELETE", branch_id, {"status":"active"}, {"status":"inactive"})
        return {"id": branch_id, "status": "inactive", "deleted_at": row["deleted_at"]}

    @router.get("/branches/{branch_id}/source-users")
    def source_users(branch_id: int, user: int = Depends(actor_dependency)):
        require_permission(user, "org.branch.read")
        if not active_branch(branch_id):
            raise HTTPException(404, "Branch not found or not effective")
        branch_assignment(user, branch_id)
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        query = select(users.c.id, users.c.employee_code, users.c.full_name, users.c.email,
                       roles.c.code.label("role_code"), roles.c.display_name.label("role_name"),
                       users.c.mobile).select_from(
            assignments.join(users, assignments.c.user_id == users.c.id).join(roles, assignments.c.role_id == roles.c.id)
        ).where(assignments.c.branch_id == branch_id, users.c.status == "active", roles.c.status == "active",
                roles.c.code.in_(("SM", "BM")), or_(users.c.exit_date.is_(None), users.c.exit_date > today()))
        with database("identity").connect() as connection:
            rows = connection.execute(query.order_by(roles.c.code, users.c.full_name)).mappings().all()
        return {"branch_id": branch_id, "items": [dict(row) for row in rows]}

    class RoleInput(BaseModel):
        code: str = Field(min_length=2, max_length=48, pattern="^[A-Z][A-Z0-9_]*$")
        display_name: str = Field(min_length=2, max_length=100)
        description: str | None = Field(default=None, max_length=255)
        status: str = Field(default="active", pattern="^(active|inactive)$")

    @router.get("/roles")
    def list_roles(user: int = Depends(actor_dependency)):
        require_permission(user, "org.role.read")
        roles, permissions = table("identity", "roles"), table("identity", "role_permission")
        with database("identity").connect() as connection:
            role_rows = connection.execute(select(roles).order_by(roles.c.display_name, roles.c.code)).mappings().all()
            permission_rows = connection.execute(select(permissions)).mappings().all()
        by_role = {}
        for row in permission_rows:
            by_role.setdefault(row["role_id"], []).append({"permission_code": row["permission_code"], "is_allowed": row["is_allowed"]})
        return {"items": [{**dict(row), "permissions": by_role.get(row["id"], []),
            "sanction_permissions": effective_sanction_permissions(row["code"], {p["permission_code"]: p["is_allowed"] for p in by_role.get(row["id"], [])})} for row in role_rows],
                "scope_change_allowed": "SUPER_ADMIN" in role_codes(user),
                "permission_codes": ["org.branch.read", "org.branch.manage", "org.employee.read", "org.employee.manage", "org.role.read", "org.role.manage", "org.bulk.manage", *SANCTION_PERMISSIONS]}

    @router.post("/roles", status_code=201)
    def create_role(data: RoleInput, user: int = Depends(actor_dependency)):
        require_permission(user, "org.role.manage")
        roles = table("identity", "roles")
        with database("identity").connect() as connection:
            if connection.scalar(select(roles.c.id).where(roles.c.code == data.code)):
                raise HTTPException(409, "Role code already exists")
        name, role = maker_context(user)
        return request_change(module="identity_org", entity="role", operation="CREATE", maker_id=user,
            maker_name=name, maker_role=role, request_data=data.model_dump(), new_value=data.model_dump(),
            approval_url="/api/org/roles", reason="Role master change")

    @router.put("/roles/{role_id}")
    def update_role(role_id: int, data: RoleInput, user: int = Depends(actor_dependency)):
        require_permission(user, "org.role.manage")
        roles = table("identity", "roles")
        with database("identity").connect() as connection:
            current = connection.execute(select(roles).where(roles.c.id == role_id)).mappings().one_or_none()
        if not current:
            raise HTTPException(404, "Role not found")
        name, role = maker_context(user)
        proposed = data.model_dump()
        return request_change(module="identity_org", entity="role", operation="UPDATE", maker_id=user,
            maker_name=name, maker_role=role, entity_id=role_id,
            request_data={"id": role_id, "values": proposed}, old_value=dict(current), new_value=proposed,
            approval_url=f"/api/org/roles/{role_id}", reason="Role master change")

    class RoleScopeInput(BaseModel):
        access_scope: str = Field(pattern="^(BRANCH|CLUSTER|REGION|ALL_BRANCHES)$")
        reason: str = Field(min_length=3, max_length=500)

    @router.put("/roles/{role_id}/access-scope")
    def update_role_scope(role_id: int, data: RoleScopeInput, user: int = Depends(actor_dependency)):
        require_permission(user, "org.role.manage")
        if len(data.reason.strip()) < 3:
            raise HTTPException(422, "Enter a reason for changing role access scope")
        if "SUPER_ADMIN" not in role_codes(user):
            raise HTTPException(403, "Only Super Admin can request a role access scope change")
        from app.modules.identity_org.services.role_scope import validate_scope
        roles = table("identity", "roles")
        with database("identity").connect() as connection:
            current = connection.execute(select(roles).where(roles.c.id == role_id)).mappings().one_or_none()
        if not current:
            raise HTTPException(404, "Role not found")
        if "access_scope" not in current:
            raise HTTPException(409, "Apply the identity database migrations before configuring access scope")
        try:
            validate_scope(current["code"], data.access_scope)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if current["status"] != "active" or current["access_scope"] == data.access_scope:
            raise HTTPException(409, "Select an active role and a different access scope")
        name, role = maker_context(user)
        return request_change(module="identity_org", entity="role", operation="UPDATE", maker_id=user,
            maker_name=name, maker_role=role, entity_id=role_id,
            request_data={"id": role_id, "values": {"access_scope": data.access_scope},
                          "previous_scope": current["access_scope"]},
            old_value={"code": current["code"], "access_scope": current["access_scope"]},
            new_value={"code": current["code"], "access_scope": data.access_scope},
            approval_url=f"/api/org/roles/{role_id}/access-scope", reason=data.reason.strip())

    @router.delete("/roles/{role_id}")
    def deactivate_role(role_id: int, user: int = Depends(actor_dependency)):
        require_permission(user, "org.role.manage")
        roles = table("identity", "roles")
        with database("identity").connect() as connection:
            current = connection.execute(select(roles).where(roles.c.id == role_id)).mappings().one_or_none()
        if not current:
            raise HTTPException(404, "Role not found")
        name, role = maker_context(user)
        return request_change(module="identity_org", entity="role", entity_id=role_id, operation="DEACTIVATE",
            maker_id=user, maker_name=name, maker_role=role, request_data={"id": role_id}, old_value=dict(current),
            new_value={"status": "inactive"}, approval_url=f"/api/org/roles/{role_id}", reason="Role deactivation")

    class PermissionMatrixInput(BaseModel):
        permissions: dict[str, bool]

    @router.put("/roles/{role_id}/permissions")
    def save_role_permissions(role_id: int, data: PermissionMatrixInput, user: int = Depends(actor_dependency)):
        require_permission(user, "org.role.manage")
        roles, matrix = table("identity", "roles"), table("identity", "role_permission")
        with database("identity").connect() as connection:
            role = connection.execute(select(roles).where(roles.c.id == role_id)).mappings().one_or_none()
            if role is None:
                raise HTTPException(404, "Role not found")
            if role["code"] in {"SUPER_ADMIN", "ADMIN"} and "SUPER_ADMIN" not in role_codes(user):
                raise HTTPException(403, "Only Super Admin can change Admin permissions")
            old_permissions = {}
            for code, allowed in data.permissions.items():
                if not re.fullmatch(r"[a-z][a-z0-9_.]{2,99}", code):
                    raise HTTPException(422, f"Invalid permission code: {code}")
                current = connection.execute(select(matrix).where(matrix.c.role_id == role_id,
                    matrix.c.permission_code == code)).mappings().one_or_none()
                old_permissions[code] = bool(current["is_allowed"]) if current else effective_sanction_permissions(role["code"], {}).get(code, False)
        name, role = maker_context(user)
        return request_change(module="identity_org", entity="role_permissions", entity_id=role_id,
            operation="UPDATE", maker_id=user, maker_name=name, maker_role=role,
            request_data={"role_id": role_id, "permissions": data.permissions}, old_value=old_permissions,
            new_value=data.permissions, approval_url=f"/api/org/roles/{role_id}/permissions", reason="Permission matrix change")

    class EmployeeInput(BaseModel):
        emp_code: str = Field(min_length=2, max_length=40, pattern="^[A-Za-z0-9_-]+$")
        name: str = Field(min_length=2, max_length=160)
        mobile: str = Field(min_length=10, max_length=24, pattern="^\\+?[0-9]{10,23}$")
        email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
        role: str = Field(min_length=2, max_length=48)
        branch_id: int = Field(gt=0)
        reporting_to: str | None = Field(default=None, max_length=40)
        status: str = Field(default="active", pattern="^(active|inactive)$")
        joining_date: date
        exit_date: date | None = None
        password: str | None = Field(default=None, min_length=12, max_length=128)

    def employee_role_and_branch(connection, role_code, branch_id):
        roles, branches = table("identity", "roles"), table("identity", "branches")
        role = connection.execute(select(roles).where(roles.c.code == role_code, roles.c.status == "active")).mappings().one_or_none()
        branch = active_branch(branch_id, connection)
        if role is None:
            raise HTTPException(422, "Active employee role not found")
        if branch is None:
            raise HTTPException(422, "Branch is inactive, deleted or outside its effective dates")
        return role, branch

    def reporting_manager(connection, reporting_code, branch_id, role_code):
        if role_code != "SM":
            if not reporting_code:
                return None
        elif not reporting_code:
            raise HTTPException(422, "Sales Managers must report to a Branch Manager in the same branch")
        if not reporting_code:
            return None
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        query = select(users.c.id).select_from(assignments.join(users, assignments.c.user_id == users.c.id)
            .join(roles, roles.c.id == assignments.c.role_id)).where(
            users.c.employee_code == reporting_code.upper(), users.c.status == "active",
            assignments.c.branch_id == branch_id, roles.c.code == "BM", roles.c.status == "active",
            or_(users.c.exit_date.is_(None), users.c.exit_date > today()))
        manager_id = connection.scalar(query)
        if manager_id is None:
            raise HTTPException(422, "Reporting employee must be an active BM assigned to the same branch")
        return manager_id

    def employee_payload(row):
        return {key: row[key] for key in row.keys() if key != "password_hash"}

    @router.get("/employees")
    def list_employees(user: int = Depends(actor_dependency), branch_id: int | None = None):
        require_permission(user, "org.employee.read")
        users, assignments, roles, branches = (table("identity", name) for name in
            ("users", "user_branch_roles", "roles", "branches"))
        manager = users.alias("reporting_manager")
        query = select(users.c.id, users.c.employee_code.label("emp_code"), users.c.full_name.label("name"),
            users.c.mobile, users.c.email, users.c.status, users.c.joining_date, users.c.exit_date,
            manager.c.employee_code.label("reporting_to"), roles.c.code.label("role"), roles.c.display_name.label("role_name"),
            branches.c.id.label("branch_id"), branches.c.branch_code, branches.c.name.label("branch_name"), branches.c.region.label("branch_region"),
            branches.c.status.label("branch_status"), branches.c.effective_from.label("branch_effective_from"),
            branches.c.effective_to.label("branch_effective_to"), branches.c.deleted_at.label("branch_deleted_at"),
            roles.c.status.label("role_status"))\
            .select_from(users.outerjoin(assignments, assignments.c.user_id == users.c.id)
                .outerjoin(roles, roles.c.id == assignments.c.role_id)
                .outerjoin(branches, branches.c.id == assignments.c.branch_id)
                .outerjoin(manager, manager.c.id == users.c.reporting_to_user_id)).order_by(users.c.employee_code)
        if branch_id:
            branch_assignment(user, branch_id)
            query = query.where(assignments.c.branch_id == branch_id)
        elif "SUPER_ADMIN" not in role_codes(user) and not has_permission(user, "org.employee.manage"):
            query = query.where(assignments.c.branch_id.in_({row["branch_id"] for row in identify(user)}))
        with database("identity").connect() as connection:
            rows = connection.execute(query).mappings().all()
            members, teams = table("identity", "team_members"), table("identity", "allocation_teams")
            today_value = today()
            member_rows = connection.execute(select(members.c.user_id, members.c.level, members.c.scope_type,
                members.c.scope_id, members.c.capacity_cap, members.c.availability, members.c.leave_from,
                members.c.leave_to, teams.c.team_code, teams.c.name.label("team_name"), teams.c.scope_type.label("team_scope_type"), teams.c.scope_id.label("team_scope_id")).select_from(
                    members.join(teams, teams.c.id == members.c.team_id)).where(
                    members.c.status == "ACTIVE", teams.c.status == "ACTIVE",
                    members.c.effective_from <= today_value,
                    or_(members.c.effective_to.is_(None), members.c.effective_to >= today_value),
                    teams.c.effective_from <= today_value,
                    or_(teams.c.effective_to.is_(None), teams.c.effective_to >= today_value))).mappings().all()
        from app.modules.identity_org.services.allocation_rules import scope_matches
        def memberships_for(row):
            region = row["branch_region"]
            return [dict(item) for item in member_rows if item["user_id"] == row["id"]
                and scope_matches(item["scope_type"], item["scope_id"], row["branch_id"], region)
                and scope_matches(item["team_scope_type"], item["team_scope_id"], row["branch_id"], region)]
        def access_reason(row):
            if row["status"] != "active": return "Employee inactive"
            if row["exit_date"] and row["exit_date"] <= today_value: return "Employee exit date passed"
            if not row["branch_id"]: return "No branch role assigned"
            if row["role_status"] != "active": return "Role inactive"
            if row["branch_deleted_at"] or row["branch_status"] != "active": return "Branch inactive"
            if row["branch_effective_from"] and row["branch_effective_from"] > today_value: return "Branch not yet effective"
            if row["branch_effective_to"] and row["branch_effective_to"] < today_value: return "Branch expired"
            return None
        return {"items": [{**employee_payload(row), "access_reason": access_reason(row), "team_memberships": memberships_for(row), **(next(iter(memberships_for(row)), None) or {
            "team_code": None, "team_name": None, "level": None, "scope_type": None,
            "scope_id": None, "capacity_cap": None, "availability": None,
            "leave_from": None, "leave_to": None})} for row in rows]}

    @router.get("/allocation-masters")
    def allocation_masters(user: int = Depends(actor_dependency)):
        require_permission(user, "org.employee.read")
        teams, members, maps, users = (table("identity", name) for name in
            ("allocation_teams", "team_members", "stage_team_map", "users"))
        with database("identity").connect() as connection:
            team_rows = connection.execute(select(teams).order_by(teams.c.team_code, teams.c.id)).mappings().all()
            member_rows = connection.execute(select(members, users.c.employee_code, users.c.full_name, users.c.email, teams.c.team_code, teams.c.name.label("team_name"))
                .select_from(members.join(users, users.c.id == members.c.user_id).join(teams, teams.c.id == members.c.team_id))
                .order_by(users.c.employee_code, members.c.id)).mappings().all()
            map_rows = connection.execute(select(maps, teams.c.team_code, teams.c.name.label("team_name"))
                .select_from(maps.join(teams, teams.c.id == maps.c.team_id))
                .order_by(maps.c.stage_code, maps.c.id)).mappings().all()
            staff = connection.execute(select(users.c.id, users.c.employee_code, users.c.full_name, users.c.email,
                users.c.status).where(users.c.status == "active").order_by(users.c.employee_code)).mappings().all()
            assignments, roles = table("identity", "user_branch_roles"), table("identity", "roles")
            access_rows = connection.execute(select(assignments.c.user_id, assignments.c.branch_id, roles.c.id.label("role_id"),
                roles.c.code.label("role_code")).select_from(assignments.join(roles, roles.c.id == assignments.c.role_id))
                .where(roles.c.status == "active")).mappings().all()
        access_by_user = {}
        for row in access_rows:
            access_by_user.setdefault(row["user_id"], []).append(dict(row))
        return {"teams": [dict(row) for row in team_rows], "members": [{**dict(row), "branch_roles": access_by_user.get(row["user_id"], [])} for row in member_rows],
                "stage_maps": [dict(row) for row in map_rows], "employees": [{**dict(row), "branch_roles": access_by_user.get(row["id"], [])} for row in staff],
                "branches": list_branches(user)["items"], "can_grant_branch_role": "SUPER_ADMIN" in role_codes(user),
                "can_edit_team_name": bool(role_codes(user) & {"ADMIN", "SUPER_ADMIN"}) and has_permission(user, "org.employee.manage")}

    class TeamNameInput(BaseModel):
        model_config = ConfigDict(extra="forbid")
        name: str = Field(min_length=2, max_length=120)
        expected_name: str = Field(min_length=1, max_length=120)
        change_reason: str = Field(min_length=5, max_length=500)

    def require_team_admin(user):
        require_permission(user, "org.employee.manage")
        if not role_codes(user) & {"ADMIN", "SUPER_ADMIN"}:
            raise HTTPException(403, "Only an administrator can edit the team name")

    @router.put("/allocation-masters/team/{team_id}/name")
    def save_team_name(team_id: int, data: TeamNameInput, user: int = Depends(actor_dependency)):
        require_team_admin(user)
        new_name, reason = data.name.strip(), data.change_reason.strip()
        if len(new_name) < 2 or len(reason) < 5:
            raise HTTPException(422, "Enter a team name and a change reason of at least five characters")
        teams = table("identity", "allocation_teams")
        with database("identity").begin() as connection:
            row = connection.execute(select(teams).where(teams.c.id == team_id).with_for_update()).mappings().one_or_none()
            if row is None:
                raise HTTPException(404, "Team not found")
            if row["status"] != "ACTIVE" or row["effective_from"] > today() or (row["effective_to"] and row["effective_to"] < today()):
                raise HTTPException(409, "Only a currently active team can be renamed")
            if row["name"] != data.expected_name:
                raise HTTPException(409, "The team name changed. Refresh and try again.")
            if row["name"] == new_name:
                raise HTTPException(422, "Enter a different team name")
            connection.execute(teams.update().where(teams.c.id == team_id).values(
                name=new_name, updated_by=user, updated_at=now()))
        audit_change(user, "allocation_team_name", team_id, "UPDATE", old_value={"name": row["name"]},
                     new_value={"name": new_name}, reason=reason)
        return {"id": team_id, "name": new_name}

    @router.get("/allocation-masters/team/{team_id}/history")
    def team_name_history(team_id: int, user: int = Depends(actor_dependency)):
        require_team_admin(user)
        rows, total = list_events({"module": "identity_org", "entity": "allocation_team_name",
                                   "entity_id": str(team_id)})
        return {"items": rows, "total": total}

    @router.post("/allocation-masters/{resource}")
    def request_allocation_master_change(resource: str, payload: dict, user: int = Depends(actor_dependency)):
        require_permission(user, "org.employee.manage")
        table_name = {"team": "allocation_teams", "team_member": "team_members",
                      "stage_map": "stage_team_map"}.get(resource)
        if not table_name:
            raise HTTPException(404, "Allocation master not found")
        required = {"team": ("team_code", "name", "scope_type", "effective_from"),
            "team_member": ("team_id", "user_id", "level", "scope_type", "capacity_cap", "availability", "effective_from"),
            "stage_map": ("stage_code", "team_id", "weight", "auto_assign", "conflict_rules", "effective_from")}[resource]
        # A single approval applies all selected branch memberships atomically.
        branch_ids = payload.get("branch_ids")
        if branch_ids is not None:
            if resource != "team_member" or payload.get("id") or payload.get("scope_type") != "BRANCH":
                raise HTTPException(422, "Multiple branches are supported when adding branch-scoped team members")
            if not isinstance(branch_ids, list) or not branch_ids or len(branch_ids) > 200:
                raise HTTPException(422, "Choose between one and 200 branches")
            try:
                branch_ids = sorted({int(value) for value in branch_ids})
                if min(branch_ids) <= 0:
                    raise ValueError()
            except (TypeError, ValueError):
                raise HTTPException(422, "Choose valid branch IDs")
            payload = {**payload, "scope_id": branch_ids[0]}
        missing = [key for key in required if payload.get(key) is None or payload.get(key) == ""]
        if missing:
            raise HTTPException(422, f"Complete required field(s): {', '.join(missing)}")
        values = dict(payload)
        values.pop("branch_ids", None)
        grant_role_id = values.pop("grant_branch_role_id", None)
        if grant_role_id is not None:
            if resource != "team_member" or values.get("scope_type") != "BRANCH" or "SUPER_ADMIN" not in role_codes(user):
                raise HTTPException(403, "Only Super Admin can request additional branch role access for a branch-scoped membership")
            if values.get("user_id") == user:
                raise HTTPException(403, "You cannot grant yourself access")
            try:
                grant_role_id = int(grant_role_id)
            except (TypeError, ValueError):
                raise HTTPException(422, "Choose an existing operational role")

        record_id = values.pop("id", None)
        effective_fields = ("effective_from", "effective_to", "leave_from", "leave_to")
        try:
            for key in effective_fields:
                if values.get(key):
                    values[key] = date.fromisoformat(str(values[key])) if isinstance(values[key], str) else values[key]
            if values.get("effective_to") and values["effective_to"] < values["effective_from"]:
                raise ValueError("Effective to must be on or after Effective from")
            if values.get("leave_from") and values.get("leave_to") and values["leave_to"] < values["leave_from"]:
                raise ValueError("Leave to must be on or after Leave from")
            if resource in {"team", "team_member"} and values.get("scope_type") not in {"GLOBAL", "REGION", "BRANCH"}:
                raise ValueError("Scope must be Global, Region or Branch")
            if resource == "stage_map":
                valid_stages = {"Application", "Pre-Ops", "Credit", "Pre-Sanction", "Sanction", "Post-Ops", "Disbursal", "QC"}
                if values.get("stage_code") not in valid_stages:
                    raise ValueError("Choose a configured workflow stage")
                if float(values["weight"]) <= 0:
                    raise ValueError("Stage weight must be greater than zero")
                values["weight"] = float(values["weight"])
                values["tat_hours"] = float(values.get("tat_hours", 24))
                if values["tat_hours"] <= 0:
                    raise ValueError("Stage time limit must be greater than zero")
                if values["stage_code"] == "Application" and values["auto_assign"]:
                    raise ValueError("Application sourcing is selected at lead creation; auto-assignment is disabled")
                if not isinstance(values["conflict_rules"], dict):
                    raise ValueError("Conflict rules must be an object")
            if resource == "team_member" and int(values["capacity_cap"]) < 1:
                raise ValueError("Capacity cap must be at least one")
            if resource == "team_member" and values["availability"] not in {"ACTIVE", "LEAVE", "INACTIVE"}:
                raise ValueError("Availability must be Active, Leave or Inactive")
            if resource in {"team", "team_member"} and values["scope_type"] in {"REGION", "BRANCH"} and not values.get("scope_id"):
                raise ValueError("Choose a region or branch for this scope")
            if resource == "team":
                values["team_code"] = str(values["team_code"]).strip().upper()
                values["status"] = str(values.get("status", "ACTIVE")).upper()
            else:
                values["status"] = str(values.get("status", "ACTIVE")).upper()
            if values["status"] not in {"ACTIVE", "INACTIVE"}:
                raise ValueError("Status must be Active or Inactive")
            for key in effective_fields:
                if isinstance(values.get(key), date):
                    values[key] = values[key].isoformat()
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        target = table("identity", table_name)
        with database("identity").connect() as connection:
            current = connection.execute(select(target).where(target.c.id == record_id)).mappings().one_or_none() if record_id else None
            if record_id and current is None:
                raise HTTPException(404, "Allocation master record not found")
            if resource in {"team", "team_member"}:
                if values["scope_type"] == "GLOBAL":
                    values["scope_id"] = None
                elif values["scope_type"] == "BRANCH" and not active_branch(values["scope_id"], connection):
                    raise HTTPException(422, "Choose an active branch for this scope")
            if resource == "team_member":
                teams_table, users_table = table("identity", "allocation_teams"), table("identity", "users")
                chosen_team = connection.execute(select(teams_table).where(teams_table.c.id == values["team_id"])).mappings().one_or_none()
                if not chosen_team:
                    raise HTTPException(422, "Choose an existing team")
                if not connection.scalar(select(users_table.c.id).where(users_table.c.id == values["user_id"])):
                    raise HTTPException(422, "Choose an existing employee")
                if values["scope_type"] == "BRANCH":
                    from app.modules.identity_org.services.allocation_rules import scope_matches
                    for branch_id in (branch_ids or [values["scope_id"]]):
                        branch = active_branch(branch_id, connection)
                        if not branch or not scope_matches(chosen_team["scope_type"], chosen_team["scope_id"], branch_id, branch["region"]):
                            raise HTTPException(422, "Selected branches must be active and within the team's scope")
                if grant_role_id is not None:
                    from app.modules.identity_org.services.approval_service import validate_team_branch_grant
                    try:
                        validate_team_branch_grant(connection, values["user_id"], grant_role_id)
                    except ValueError as exc:
                        raise HTTPException(422, str(exc)) from exc
            if resource == "stage_map":
                team_table = table("identity", "allocation_teams")
                if not connection.scalar(select(team_table.c.id).where(team_table.c.id == values["team_id"])):
                    raise HTTPException(422, "Choose an existing team")
        name, role = maker_context(user)
        result = request_change(module="identity_org", entity="allocation_master", entity_id=record_id,
            operation="UPSERT", maker_id=user, maker_name=name, maker_role=role,
            request_data={"resource": resource, "id": record_id, "values": values, **({"branch_ids": branch_ids} if branch_ids is not None else {}), **({"grant_branch_role_id": grant_role_id} if grant_role_id is not None else {})},
            old_value=dict(current) if current else None, new_value={"resource": resource, **values, **({"branch_ids": branch_ids} if branch_ids is not None else {}), **({"grant_branch_role_id": grant_role_id, "grant_branch_access": True} if grant_role_id is not None else {})},
            approval_url=f"/api/org/allocation-masters/{resource}", reason=f"{resource.replace('_', ' ').title()} master change")
        return {"status": "PENDING_APPROVAL", **result}

    def validate_dates(data):
        if data.exit_date and data.exit_date < data.joining_date:
            raise HTTPException(422, "Exit date must be on or after joining date")

    @router.post("/employees", status_code=201)
    def create_employee(data: EmployeeInput, user: int = Depends(actor_dependency)):
        require_permission(user, "org.employee.manage")
        if not data.password:
            raise HTTPException(422, "Initial password is required")
        validate_dates(data)
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        with database("identity").begin() as connection:
            role, _ = employee_role_and_branch(connection, data.role, data.branch_id)
            manager_id = reporting_manager(connection, data.reporting_to, data.branch_id, data.role)
            stamp = now()
            try:
                result = connection.execute(users.insert().values(employee_code=data.emp_code.upper(),
                    full_name=data.name.strip(), mobile=data.mobile, email=str(data.email).lower(),
                    password_hash=password_hash(data.password), status=data.status,
                    joining_date=data.joining_date, exit_date=data.exit_date, reporting_to_user_id=manager_id))
            except Exception as exc:
                if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
                    raise HTTPException(409, "Employee code, mobile or email already exists") from exc
                raise
            employee_id = result.inserted_primary_key[0]
            connection.execute(assignments.insert().values(user_id=employee_id, branch_id=data.branch_id, role_id=role["id"]))
            row = connection.execute(select(users).where(users.c.id == employee_id)).mappings().one()
        audit_change(user, "employee", employee_id, "CREATE", data.branch_id, None,
            {"emp_code": data.emp_code.upper(), "name": data.name.strip(), "role": data.role, "branch_id": data.branch_id, "status": row["status"]})
        return {**employee_payload(row), "emp_code": data.emp_code.upper(), "name": data.name.strip(),
                "role": data.role, "branch_id": data.branch_id, "reporting_to": data.reporting_to}

    @router.put("/employees/{employee_id}")
    def update_employee(employee_id: int, data: EmployeeInput, user: int = Depends(actor_dependency)):
        require_permission(user, "org.employee.manage")
        validate_dates(data)
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        with database("identity").begin() as connection:
            current = connection.execute(select(users).where(users.c.id == employee_id)).mappings().one_or_none()
            if current is None:
                raise HTTPException(404, "Employee not found")
            role, _ = employee_role_and_branch(connection, data.role, data.branch_id)
            manager_id = reporting_manager(connection, data.reporting_to, data.branch_id, data.role)
            if manager_id == employee_id:
                raise HTTPException(422, "Employee cannot report to themselves")
            values = {"employee_code": data.emp_code.upper(), "full_name": data.name.strip(), "mobile": data.mobile,
                "email": str(data.email).lower(), "status": data.status, "joining_date": data.joining_date,
                "exit_date": data.exit_date, "reporting_to_user_id": manager_id}
            if data.password:
                values["password_hash"] = password_hash(data.password)
            try:
                connection.execute(users.update().where(users.c.id == employee_id).values(**values))
            except Exception as exc:
                if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
                    raise HTTPException(409, "Employee code, mobile or email already exists") from exc
                raise
            # Profile edits must never replace all of an employee's branch access.
            # Changes to branch roles are separately approved in Employee Access.
            existing = connection.execute(select(assignments.c.user_id).where(
                assignments.c.user_id == employee_id, assignments.c.branch_id == data.branch_id,
                assignments.c.role_id == role["id"])).first()
            if not existing:
                raise HTTPException(409, "Use Employee access to request a branch or role change before editing this profile")
            row = connection.execute(select(users).where(users.c.id == employee_id)).mappings().one()
        audit_change(user, "employee", employee_id, "UPDATE", data.branch_id, None,
            {"emp_code": data.emp_code.upper(), "name": data.name.strip(), "role": data.role, "branch_id": data.branch_id, "status": row["status"]})
        return {**employee_payload(row), "emp_code": data.emp_code.upper(), "name": data.name.strip(),
                "role": data.role, "branch_id": data.branch_id, "reporting_to": data.reporting_to}

    @router.delete("/employees/{employee_id}")
    def deactivate_employee(employee_id: int, user: int = Depends(actor_dependency)):
        require_permission(user, "org.employee.manage")
        users = table("identity", "users")
        with database("identity").begin() as connection:
            result = connection.execute(users.update().where(users.c.id == employee_id, users.c.status == "active")
                .values(status="inactive", exit_date=today()))
            if result.rowcount != 1:
                raise HTTPException(404, "Active employee not found")
        audit_change(user, "employee", employee_id, "DEACTIVATE", None, {"status":"active"}, {"status":"inactive"})
        return {"id": employee_id, "status": "inactive", "exit_date": today()}

    TEMPLATE_HEADERS = {
        "branch": ["branch_code", "name", "region", "cluster", "effective_from", "effective_to"],
        "employee": ["emp_code", "name", "mobile", "email", "role", "branch_code", "reporting_to", "status", "joining_date", "exit_date", "initial_password"],
    }

    @router.get("/bulk/{entity}/template.xlsx")
    def bulk_template(entity: str, user: int = Depends(actor_dependency)):
        require_permission(user, "org.bulk.manage")
        if entity not in TEMPLATE_HEADERS:
            raise HTTPException(404, "Bulk entity must be branch or employee")
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = entity.title()
        sheet.append(TEMPLATE_HEADERS[entity])
        sheet.freeze_panes = "A2"
        output = io.BytesIO()
        workbook.save(output)
        output.seek(0)
        return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{entity}_template.xlsx"'})

    def cell_text(value):
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        text = str(value).strip()
        return text or None

    @router.post("/bulk/{entity}/dry-run")
    def bulk_dry_run(entity: str, file: UploadFile = File(...), user: int = Depends(actor_dependency)):
        require_permission(user, "org.bulk.manage")
        if entity not in TEMPLATE_HEADERS:
            raise HTTPException(404, "Bulk entity must be branch or employee")
        if not file.filename or not file.filename.lower().endswith(".xlsx"):
            raise HTTPException(422, "Upload an .xlsx Excel workbook")
        content = file.file.read()
        if len(content) > 10_000_000:
            raise HTTPException(413, "Excel workbook exceeds the 10 MB upload limit")
        try:
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:
            raise HTTPException(422, "Excel workbook could not be opened") from exc
        sheet = workbook.active
        header_values = [cell_text(value).lower() if cell_text(value) else "" for value in next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())]
        missing_headers = [header for header in TEMPLATE_HEADERS[entity] if header not in header_values]
        if missing_headers:
            raise HTTPException(422, "Missing headers: " + ", ".join(missing_headers))
        positions = {header: header_values.index(header) for header in TEMPLATE_HEADERS[entity]}
        rows, errors, seen = [], [], set()
        branches = table("identity", "branches")
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        with database("identity").connect() as connection:
            existing_branch_codes = {code for code in connection.execute(select(branches.c.branch_code).where(branches.c.deleted_at.is_(None))).scalars() if code}
            existing_emp_codes = {code.upper() for code in connection.execute(select(users.c.employee_code)).scalars()}
            existing_emails = {email.lower() for email in connection.execute(select(users.c.email).where(users.c.email.is_not(None))).scalars()}
            existing_mobiles = set(connection.execute(select(users.c.mobile).where(users.c.mobile.is_not(None))).scalars())
            active_roles = {code for code in connection.execute(select(roles.c.code).where(roles.c.status == "active")).scalars()}
            branch_map = {row["branch_code"]: row["id"] for row in connection.execute(select(branches.c.id, branches.c.branch_code).where(branches.c.status == "active", branches.c.deleted_at.is_(None))).mappings()}
            bm_lookup = set(connection.execute(select(users.c.employee_code, assignments.c.branch_id).select_from(
                users.join(assignments, assignments.c.user_id == users.c.id).join(roles, roles.c.id == assignments.c.role_id)
            ).where(users.c.status == "active", roles.c.code == "BM", roles.c.status == "active")).all())
        for row_number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            if not any(value is not None and str(value).strip() for value in values):
                continue
            raw = {header: cell_text(values[index]) if index < len(values) else None for header, index in positions.items()}
            row_errors = []
            try:
                if entity == "branch":
                    code = (raw["branch_code"] or "").upper()
                    if not re.fullmatch(r"[A-Z0-9_-]{2,32}", code): row_errors.append("Invalid branch_code")
                    if not raw["name"]: row_errors.append("name is required")
                    if code in existing_branch_codes: row_errors.append("branch_code already exists")
                    if code in seen: row_errors.append("duplicate branch_code in workbook")
                    start_date = date.fromisoformat(raw["effective_from"]) if raw["effective_from"] else today()
                    end_date = date.fromisoformat(raw["effective_to"]) if raw["effective_to"] else None
                    if end_date and end_date < start_date: row_errors.append("effective_to precedes effective_from")
                    record = {"branch_code": code, "name": raw["name"], "region": raw["region"], "cluster": raw["cluster"],
                              "effective_from": start_date.isoformat(), "effective_to": end_date.isoformat() if end_date else None}
                    seen.add(code)
                else:
                    code = (raw["emp_code"] or "").upper()
                    role_code = (raw["role"] or "").upper()
                    branch_code = (raw["branch_code"] or "").upper()
                    if not re.fullmatch(r"[A-Z0-9_-]{2,40}", code): row_errors.append("Invalid emp_code")
                    if not raw["name"]: row_errors.append("name is required")
                    if not raw["mobile"] or not re.fullmatch(r"\+?[0-9]{10,23}", raw["mobile"]): row_errors.append("Invalid mobile")
                    if not raw["email"] or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", raw["email"]): row_errors.append("Invalid email")
                    if code in existing_emp_codes: row_errors.append("emp_code already exists")
                    if "emp:" + code in seen: row_errors.append("duplicate emp_code in workbook")
                    if role_code not in active_roles: row_errors.append("role is not active")
                    if branch_code not in branch_map: row_errors.append("branch_code does not identify an active branch")
                    if not raw["initial_password"] or len(raw["initial_password"]) < 12: row_errors.append("initial_password must be at least 12 characters")
                    if raw["email"] and raw["email"].lower() in existing_emails: row_errors.append("email already exists")
                    if raw["mobile"] and raw["mobile"] in existing_mobiles: row_errors.append("mobile already exists")
                    if raw["email"] and "email:" + raw["email"].lower() in seen: row_errors.append("duplicate email in workbook")
                    if raw["mobile"] and "mobile:" + raw["mobile"] in seen: row_errors.append("duplicate mobile in workbook")
                    start_date = date.fromisoformat(raw["joining_date"]) if raw["joining_date"] else None
                    exit_date = date.fromisoformat(raw["exit_date"]) if raw["exit_date"] else None
                    if not start_date: row_errors.append("joining_date is required")
                    if exit_date and start_date and exit_date < start_date: row_errors.append("exit_date precedes joining_date")
                    reporting = (raw["reporting_to"] or "").upper() or None
                    if role_code == "SM" and (not reporting or (reporting, branch_map.get(branch_code)) not in bm_lookup):
                        row_errors.append("SM must report to an active BM in the same branch")
                    record = {"emp_code": code, "name": raw["name"], "mobile": raw["mobile"], "email": raw["email"].lower() if raw["email"] else None,
                        "role": role_code, "branch_id": branch_map.get(branch_code), "reporting_to": reporting,
                        "status": raw["status"].lower() if raw["status"] else "active",
                        "joining_date": start_date.isoformat() if start_date else None, "exit_date": exit_date.isoformat() if exit_date else None,
                        "password_hash": password_hash(raw["initial_password"] or "invalid")}
                    if record["status"] not in {"active", "inactive"}: row_errors.append("status must be active or inactive")
                    seen.update({"emp:" + code, "email:" + (raw["email"] or "").lower(), "mobile:" + (raw["mobile"] or "")})
                rows.append(record)
            except (ValueError, TypeError) as exc:
                row_errors.append("Invalid date or cell value")
                rows.append(raw)
            if row_errors:
                errors.append({"row_number": row_number, "emp_code" if entity == "employee" else "branch_code": raw.get("emp_code" if entity == "employee" else "branch_code"), "errors": row_errors})
        if not rows:
            raise HTTPException(422, "Workbook contains no data rows")
        batch_id = str(uuid.uuid4())
        imports = table("identity", "org_bulk_imports")
        with database("identity").begin() as connection:
            connection.execute(imports.insert().values(batch_id=batch_id, entity_type=entity, rows_payload=rows,
                row_errors=errors, status="DRY_RUN", created_by=user, created_at=now()))
        return {"batch_id": batch_id, "entity": entity, "total_rows": len(rows), "valid_rows": len(rows)-len(errors),
                "invalid_rows": len(errors), "errors": errors, "can_commit": not errors}

    class BulkCommit(BaseModel):
        batch_id: str = Field(min_length=36, max_length=36)

    @router.post("/bulk/{entity}/commit")
    def bulk_commit(entity: str, data: BulkCommit, user: int = Depends(actor_dependency)):
        require_permission(user, "org.bulk.manage")
        imports = table("identity", "org_bulk_imports")
        branches = table("identity", "branches")
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        stamp = now()
        branch_events = []
        with database("identity").begin() as identity_conn:
            batch = identity_conn.execute(select(imports).where(imports.c.batch_id == data.batch_id,
                imports.c.entity_type == entity).with_for_update()).mappings().one_or_none()
            if batch is None: raise HTTPException(404, "Import batch not found")
            if batch["status"] != "DRY_RUN": raise HTTPException(409, "Import batch has already been committed")
            if batch["row_errors"]: raise HTTPException(409, "Fix every row error and upload a new workbook before commit")
            count = 0
            for row in batch["rows_payload"]:
                if entity == "branch":
                    result = identity_conn.execute(branches.insert().values(branch_code=row["branch_code"], name=row["name"],
                        region=row["region"], cluster=row["cluster"], status="active", effective_from=date.fromisoformat(row["effective_from"]),
                        effective_to=date.fromisoformat(row["effective_to"]) if row["effective_to"] else None,
                        created_at=stamp, updated_at=stamp))
                    branch_id = result.inserted_primary_key[0]
                    branch_events.append(BranchChangedV1(branch_id=branch_id, branch_code=row["branch_code"],
                        name=row["name"], status="active"))
                else:
                    role = identity_conn.execute(select(roles).where(roles.c.code == row["role"], roles.c.status == "active")).mappings().one()
                    branch = identity_conn.execute(select(branches).where(branches.c.id == row["branch_id"],
                        branches.c.status == "active", branches.c.deleted_at.is_(None))).mappings().one()
                    manager_id = reporting_manager(identity_conn, row["reporting_to"], row["branch_id"], row["role"])
                    result = identity_conn.execute(users.insert().values(employee_code=row["emp_code"], full_name=row["name"],
                        mobile=row["mobile"], email=row["email"], password_hash=row["password_hash"], status=row["status"],
                        joining_date=date.fromisoformat(row["joining_date"]), exit_date=date.fromisoformat(row["exit_date"]) if row["exit_date"] else None,
                        reporting_to_user_id=manager_id))
                    identity_conn.execute(assignments.insert().values(user_id=result.inserted_primary_key[0],
                        branch_id=branch["id"], role_id=role["id"]))
                count += 1
            identity_conn.execute(imports.update().where(imports.c.id == batch["id"]).values(
                status="COMMITTED", committed_by=user, committed_at=stamp))
        for event in branch_events:
            event_bus.publish(BRANCH_CHANGED, BRANCH_CHANGED_VERSION, event)
        return {"batch_id": data.batch_id, "entity": entity, "committed_rows": count, "status": "COMMITTED"}

    return router


class RoleAssignment(BaseModel):
    employee_id: int = Field(gt=0)
    role_id: int = Field(gt=0)
    grant: bool


def create_employee_access_router(database, table, actor_dependency, branch_access, identify):
    """Build the existing employee-access endpoints at their original URL paths."""
    router = APIRouter(tags=["Employee Access"])

    def maker_context(user_id):
        users = table("identity", "users")
        with database("identity").connect() as connection:
            name = connection.scalar(select(users.c.full_name).where(users.c.id == user_id))
        roles = sorted(row["code"] for row in identify(user_id))
        return name or f"Employee {user_id}", ",".join(roles) or "UNKNOWN"

    @router.get("/api/branches/{branch}/employee-access")
    def employee_access(branch: int, user: int = Depends(actor_dependency)):
        branch_access(user, branch, {"SUPER_ADMIN"})
        users, roles, assignments = (table("identity", name) for name in (
            "users", "roles", "user_branch_roles"
        ))
        with database("identity").connect() as connection:
            employees = connection.execute(select(users.c.id, users.c.employee_code, users.c.full_name, users.c.status)
                .order_by(users.c.employee_code)).mappings().all()
            role_options = connection.execute(select(roles.c.id, roles.c.code, roles.c.display_name).where(roles.c.status == "active").order_by(roles.c.code)).mappings().all()
            mappings = connection.execute(select(assignments).where(assignments.c.branch_id == branch)).mappings().all()
        changes, _ = list_events({"branch_id": branch, "module": "identity_org", "entity": "employee_access"}, 1, 50)
        transfers, _ = list_events({"branch_id": branch, "module": "identity_org", "entity": "employee_transfer"}, 1, 50)
        changes = [{"id": item["id"], "created_at": item["occurred_at"],
            "employee_id": (item.get("new_value") or {}).get("employee_id") or (int(item["entity_id"]) if str(item.get("entity_id", "")).isdigit() else None),
            "role_id": (item.get("new_value") or {}).get("role_id"),
            "role_code": (item.get("new_value") or {}).get("role"),
            "destination_branch_id": (item.get("new_value") or {}).get("branch_id") if item["entity"] == "employee_transfer" else None,
            "actor_id": item.get("actor_id"), "action": item["action"], "reason": item.get("reason")}
            for item in sorted(changes + transfers, key=lambda row: row["occurred_at"], reverse=True)[:50]]
        return {"employees": employees, "roles": role_options, "assignments": mappings, "audit": changes}

    class TransferInput(BaseModel):
        employee_id: int = Field(gt=0)
        role_id: int = Field(gt=0)
        to_branch_id: int = Field(gt=0)
        reporting_to_user_id: int | None = None
        reason: str = Field(min_length=5, max_length=500)

    @router.post("/api/branches/{branch}/employee-transfer")
    def transfer_employee(branch: int, data: TransferInput, user: int = Depends(actor_dependency)):
        # Super Admin can repair access even when the source branch has expired.
        if not any(row["code"] == "SUPER_ADMIN" for row in identify(user)):
            raise HTTPException(403, "Only Super Admin can request a branch transfer")
        if data.employee_id == user:
            raise HTTPException(403, "Your own branch assignment cannot be transferred")
        from app.modules.identity_org.services.branch_transfer import validate_transfer
        payload = {**data.model_dump(), "from_branch_id": branch}
        try:
            with database("identity").begin() as connection:
                old, new, manager_id = validate_transfer(connection, payload)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        name, maker_role = maker_context(user)
        return request_change(module="identity_org", entity="employee_transfer", entity_id=data.employee_id,
            operation="TRANSFER", maker_id=user, maker_name=name, maker_role=maker_role,
            branch_id=branch, request_data=payload, old_value=old,
            new_value={**new, "reporting_to_user_id": manager_id, "effective": "ON_APPROVAL"},
            approval_url=f"/api/branches/{branch}/employee-transfer", reason=data.reason)

    @router.post("/api/branches/{branch}/employee-access")
    def change_employee_access(branch: int, data: RoleAssignment, user: int = Depends(actor_dependency)):
        branch_access(user, branch, {"SUPER_ADMIN"})
        users, roles, assignments = (table("identity", name) for name in (
            "users", "roles", "user_branch_roles"
        ))
        values = {"user_id": data.employee_id, "branch_id": branch, "role_id": data.role_id}
        with database("identity").connect() as connection:
            role = connection.scalar(select(roles.c.code).where(roles.c.id == data.role_id))
            employee = connection.execute(select(users.c.id, users.c.full_name).where(users.c.id == data.employee_id)).mappings().one_or_none()
            exists = connection.execute(select(assignments).filter_by(**values)).first()
        if not role or not employee:
            raise HTTPException(404, "Employee or role unavailable")
        if role == "SUPER_ADMIN" or data.employee_id == user:
            raise HTTPException(403, "This assignment is managed separately")
        if data.grant == bool(exists):
            return {"changed": False}
        name, maker_role = maker_context(user)
        return request_change(module="identity_org", entity="employee_access", entity_id=data.employee_id,
            operation="GRANT" if data.grant else "REVOKE", maker_id=user, maker_name=name, maker_role=maker_role,
            branch_id=branch, request_data={"employee_id": data.employee_id, "role_id": data.role_id,
                "branch_id": branch, "grant": data.grant},
            old_value={"assigned": bool(exists)}, new_value={"assigned": data.grant, "role": role, "role_id": data.role_id, "employee_id": data.employee_id},
            approval_url=f"/api/branches/{branch}/employee-access", reason="Employee access change")

    return router
