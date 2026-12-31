"""Resolve effective branch grants from approved role scope and existing anchors.

No branch assignments are copied. Revoking the last anchor or deactivating the
role removes expanded access immediately. Team eligibility remains independent.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select, true

SCOPES = ("BRANCH", "CLUSTER", "REGION", "ALL_BRANCHES")
BRANCH_ONLY_ROLES = {"SM", "BM", "SUPER_ADMIN", "ADMIN"}


def validate_scope(code, scope):
    if scope not in SCOPES or (code in BRANCH_ONLY_ROLES and scope != "BRANCH"):
        raise ValueError("Select a supported scope. Sales and administrator roles retain their existing branch rules.")


def effective_assignments_query(users, roles, assignments, branches=None, *, branch_id=None):
    """Select active employee role grants, labelled with the effective branch.

    Older schemas without the scope column retain physical branch-only grants.
    An expanded scope always requires an effective anchor AND target branch.
    """
    from app.modules.identity_org.services.identity_service import (
        effective_branch_conditions,
    )

    source = assignments.join(roles, assignments.c.role_id == roles.c.id).join(
        users, assignments.c.user_id == users.c.id)
    target_id = assignments.c.branch_id
    query_conditions = [users.c.status == "active", roles.c.status == "active"]
    if users.c.get("exit_date") is not None:
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        query_conditions.append(or_(users.c.exit_date.is_(None), users.c.exit_date > today))
    if roles.c.get("access_scope") is not None:
        if branches is None:
            raise ValueError("Branch metadata is required to resolve role scope")
        target = branches.alias("scope_target")
        anchor = branches.alias("scope_anchor")
        source = source.join(target, true())
        target_id = target.c.id
        wide = [roles.c.access_scope == "ALL_BRANCHES"]
        if "region" in branches.c:
            region_match = and_(anchor.c.region.is_not(None), anchor.c.region != "",
                                anchor.c.region == target.c.region)
            wide.append(and_(roles.c.access_scope == "REGION", region_match))
            if "cluster" in branches.c:
                wide.append(and_(roles.c.access_scope == "CLUSTER", region_match,
                                 anchor.c.cluster.is_not(None), anchor.c.cluster != "",
                                 anchor.c.cluster == target.c.cluster))
        expanded = select(anchor.c.id).where(
            anchor.c.id == assignments.c.branch_id, *effective_branch_conditions(anchor),
            or_(*wide)).correlate(assignments, roles, target).exists()
        query_conditions.extend([
            or_(and_(assignments.c.branch_id == target_id, roles.c.code == "SUPER_ADMIN"),
                and_(*effective_branch_conditions(target),
                     or_(assignments.c.branch_id == target_id,
                         and_(roles.c.code.not_in(BRANCH_ONLY_ROLES), expanded)))),
        ])
    if branch_id is not None:
        query_conditions.append(target_id == branch_id)
    return select(assignments.c.user_id, assignments.c.role_id, target_id.label("branch_id"),
                  roles.c.code).select_from(source).where(*query_conditions)
