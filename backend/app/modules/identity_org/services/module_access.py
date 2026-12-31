"""Module membership derived from approved employee branch-role assignments."""
from contextvars import ContextVar
import asyncio

from fastapi import HTTPException
from fastapi.responses import JSONResponse

# LMS_ is reserved for LMS-only roles. Existing LOS roles retain their meaning,
# including ACCOUNTS, which is still used by the existing LOS payout workflow.
LMS_ROLE_NAMES = {
    "LMS_OPERATIONS": "LMS Operations",
    "LMS_COLLECTION_EXECUTIVE": "LMS Collection Executive",
    "LMS_COLLECTION_MANAGER": "LMS Collection Manager",
    "LMS_BRANCH_MANAGER": "LMS Branch Manager",
    "LMS_CLUSTER_MANAGER": "LMS Cluster Manager",
    "LMS_REGION_MANAGER": "LMS Region Manager",
    "LMS_HO_MANAGER": "LMS Head Office Manager",
    "LMS_ACCOUNTS_MAKER": "LMS Accounts Maker",
    "LMS_ACCOUNTS_CHECKER": "LMS Accounts Checker",
    "LMS_COMPLIANCE": "LMS Compliance",
    "LMS_AUDITOR": "LMS Auditor",
}
request_module = ContextVar("request_module", default=None)


def is_lms_role(code):
    return code == "LMS" or code.startswith("LMS_")


def role_in_module(code, module):
    return code == "SUPER_ADMIN" or (is_lms_role(code) == (module == "LMS"))


def resolve_module_access(assignments, active_branches):
    """Branch scope is an explicit grant, never inferred from a manager title."""
    all_branches = sorted({row["id"] for row in active_branches})
    active_ids = set(all_branches)
    result = {}
    for module in ("LOS", "LMS"):
        eligible = [row for row in assignments if role_in_module(row["code"], module)]
        if not eligible:
            continue
        codes = sorted({row["code"] for row in eligible})
        scope = all_branches if "SUPER_ADMIN" in codes else sorted(
            {row["branch_id"] for row in eligible} & active_ids)
        result[module] = {"role_codes": codes, "branch_ids": scope}
    return result


def module_access(user_id):
    from app.modules.identity_org.services.identity_service import identify
    from app.modules.identity_org.services.application_context import accessible_branches

    # Read the entire approved identity grant, not a previous module's scope.
    token = request_module.set(None)
    try:
        return resolve_module_access(identify(user_id), accessible_branches(user_id))
    finally:
        request_module.reset(token)


def require_module(user_id, module, branch_id=None):
    grant = module_access(user_id).get(module)
    if grant is None:
        raise HTTPException(403, f"{module} module access is not assigned.")
    if branch_id is not None and branch_id not in grant["branch_ids"]:
        raise HTTPException(403, "This branch is not assigned to your module role.")
    return grant


def los_request(path):
    """Default-deny non-LMS business endpoints for LMS-only accounts."""
    shared = {"/api/login", "/api/session", "/api/logout",
              "/api/view-as/exit"}
    return path.startswith("/api/") and path.rstrip("/") not in shared and not (
        path.rstrip("/") == "/api/lms" or path.startswith("/api/lms/"))

async def guard_los_request(incoming, call_next):
    """Enforce the same boundary across every legacy LOS route."""
    from app.modules.identity_org.services.identity_service import current_actor

    if not los_request(incoming.url.path) or not incoming.cookies.get("ay_session"):
        return await call_next(incoming)
    try:
        user_id = await asyncio.to_thread(current_actor, incoming.cookies.get("ay_session"),
                                         incoming.cookies.get("ay_view_as"))
        await asyncio.to_thread(require_module, user_id, "LOS")
    except HTTPException as failure:
        return JSONResponse(status_code=failure.status_code, content={"detail": failure.detail})
    token = request_module.set("LOS")
    try:
        return await call_next(incoming)
    finally:
        request_module.reset(token)
