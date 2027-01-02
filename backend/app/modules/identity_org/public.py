"""Stable identity_org interface for the app composition root and other modules.

Other business modules may import only functions listed in ``__all__`` from this
file; they must not import identity_org internals, models, repositories or tables.
"""
from typing import Annotated

from fastapi import Depends

from app.modules.identity_org.services.application_context import accessible_branches, branch_snapshot, branch_sourcing_employees, branch_employees_by_roles, credit_allocation_candidates, employee_snapshot, employee_brief
from app.modules.identity_org.services.allocation_rules import scope_matches, stage_role_matches
from app.modules.identity_org.services.identity_service import (
    branch_access,
    current_actor,
    has_role,
    identify,
    permission_codes,
    sanction_permissions,
    require_master_role,
    require_super_admin,
    role_codes,
    allocation_stage_team,
    reserve_allocation_member,
    allocation_stage_weights,
    allocation_member_available,
)

from app.modules.identity_org.services.los_access import (
    los_role_codes, los_branch_access, active_los_employees, stage_roles, can_view_los_stage, GLOBAL_LOS_ROLES,
)

Actor = Annotated[int, Depends(current_actor)]


def create_router(database, table, password_hash):
    """Build identity and organization routers without changing their public URLs."""
    from app.modules.identity_org.api.auth import router as auth_router
    from app.modules.identity_org.api.org import create_employee_access_router, create_org_router
    from fastapi import APIRouter

    router = APIRouter()
    router.include_router(auth_router)
    router.include_router(create_org_router(database, table, current_actor, identify, password_hash))
    router.include_router(create_employee_access_router(database, table, current_actor, branch_access, identify))
    return router


def require_access_admin(user_id: int, branch_id: int):
    return branch_access(user_id, branch_id, {"SUPER_ADMIN"})


def register_approval_handlers():
    from app.modules.identity_org.services.approval_service import apply_identity_change
    from app.shared.maker_checker import register_approval_handler
    register_approval_handler("identity_org", apply_identity_change)


__all__ = [
    "los_role_codes", "los_branch_access", "active_los_employees", "stage_roles", "can_view_los_stage", "GLOBAL_LOS_ROLES", "accessible_branches", "branch_snapshot", "branch_sourcing_employees", "branch_employees_by_roles", "credit_allocation_candidates", "employee_snapshot", "employee_brief", "Actor", "branch_access", "create_router", "current_actor", "has_role", "identify",
    "permission_codes", "sanction_permissions", "register_approval_handlers", "require_access_admin", "require_master_role", "require_super_admin", "role_codes",
    "scope_matches", "stage_role_matches", "allocation_stage_team", "reserve_allocation_member", "allocation_stage_weights", "allocation_member_available",
]
