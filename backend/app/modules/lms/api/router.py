"""Branch-scoped read-only LMS loan boarding workspace."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError

from app.modules.identity_org.public import accessible_branches, require_module
from app.modules.lms.repositories import boarding
from app.modules.lms.services.boarding import BoardingBlocked


def create_router(actor_dependency):
    router = APIRouter(prefix="/api/lms", tags=["LMS"])

    def branch_scope(user, branch_id=None):
        grant = require_module(user, "LMS", branch_id)
        return grant, [branch_id] if branch_id is not None else grant["branch_ids"]

    def read(operation, *args):
        try:
            return operation(*args)
        except (RuntimeError, SQLAlchemyError):
            raise HTTPException(503, "LMS loan data is unavailable. Ask the administrator to apply LMS migrations and refresh.") from None

    @router.get("/workspace")
    def workspace(branch_id: int | None = Query(default=None, gt=0),
                  user: int = Depends(actor_dependency)):
        grant, scope = branch_scope(user, branch_id)
        branches = [row for row in accessible_branches(user) if row["id"] in grant["branch_ids"]]
        return {"module": "LMS", "role_codes": grant["role_codes"], "branches": branches,
                "selected_branch_id": branch_id, "loan_boarding_available": True,
                "summary": read(boarding.summary, scope)}

    @router.get("/accounts")
    def accounts(branch_id: int | None = Query(default=None, gt=0), search: str = Query(default="", max_length=100),
                 page: int = Query(default=1, ge=1), page_size: int = Query(default=25, ge=1, le=100),
                 mode: Literal["ALL", "TEST", "LIVE"] = "ALL", user: int = Depends(actor_dependency)):
        _, scope = branch_scope(user, branch_id)
        return read(boarding.list_accounts, scope, search.strip(), page, page_size, mode)

    @router.get("/accounts/{application_id}")
    def account(application_id: int, user: int = Depends(actor_dependency)):
        _, scope = branch_scope(user)
        result = read(boarding.get_account, scope, application_id)
        if result is None:
            raise HTTPException(404, "Loan account is not available in your assigned branches.")
        return result

    @router.get("/accounts/{application_id}/ledger")
    def ledger(application_id: int, user: int = Depends(actor_dependency)):
        _, scope = branch_scope(user)
        try:
            result = read(boarding.get_ledger, scope, application_id)
        except BoardingBlocked as exc:
            raise HTTPException(409, str(exc)) from None
        if result is None:
            raise HTTPException(404, "Loan account is not available in your assigned branches.")
        return result

    @router.get("/boarding-issues")
    def boarding_issues(branch_id: int | None = Query(default=None, gt=0), page: int = Query(default=1, ge=1),
                        page_size: int = Query(default=25, ge=1, le=100), user: int = Depends(actor_dependency)):
        _, scope = branch_scope(user, branch_id)
        return read(boarding.list_issues, scope, page, page_size)

    return router
