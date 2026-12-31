"""LMS workspace foundation. Only authorized module access is exposed."""
from fastapi import APIRouter, Depends, Query

from app.modules.identity_org.public import accessible_branches, require_module


def create_router(actor_dependency):
    router = APIRouter(prefix="/api/lms", tags=["LMS"])

    @router.get("/workspace")
    def workspace(branch_id: int | None = Query(default=None, gt=0),
                  user: int = Depends(actor_dependency)):
        grant = require_module(user, "LMS", branch_id)
        branches = [row for row in accessible_branches(user) if row["id"] in grant["branch_ids"]]
        return {"module": "LMS", "role_codes": grant["role_codes"], "branches": branches,
                "selected_branch_id": branch_id, "loan_boarding_available": False}

    return router
