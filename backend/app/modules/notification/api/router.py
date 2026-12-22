"""Template administration APIs with maker-checker approval."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.modules.identity_org.public import require_master_role
from app.modules.notification.schemas.templates import TemplateInput
from app.modules.notification.services.template_service import (
    create_template, decide_template, delete_template, list_master_templates, revise_template, save_current_template,
)
from app.shared.db import database, table
from sqlalchemy import select


def create_router(actor_dependency):
    router = APIRouter(prefix="/api/notification/templates", tags=["Notification Templates"])

    def require_writer(user):
        require_master_role(user, {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER"})

    @router.get("")
    def list_templates(search: str | None = None, channel: str | None = None, event_name: str | None = None,
                       page: int = Query(default=1, ge=1), page_size: int = Query(default=50, ge=1, le=200),
                       current_only: bool = False, user: int = Depends(actor_dependency)):
        require_master_role(user, {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER", "POLICY_APPROVER"})
        return list_master_templates(search, channel, event_name, page, page_size, current_only)

    @router.post("", status_code=201)
    def create(data: TemplateInput, user: int = Depends(actor_dependency), direct: bool = False):
        if direct:
            require_master_role(user, {"SUPER_ADMIN", "ADMIN"})
            return save_current_template(data, user)
        require_writer(user)
        return create_template(data, user)

    @router.get("/history/{template_code}")
    def history(template_code: str, user: int = Depends(actor_dependency)):
        require_master_role(user, {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER", "POLICY_APPROVER"})
        target = table("notification", "templates")
        with database("notification").connect() as connection:
            rows = connection.execute(select(target).where(target.c.template_code == template_code.upper())
                .order_by(target.c.version.desc())).mappings().all()
        return {"items": [dict(row) for row in rows]}

    @router.get("/{template_id}")
    def get(template_id: int, user: int = Depends(actor_dependency)):
        require_master_role(user, {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER", "POLICY_APPROVER"})
        target = table("notification", "templates")
        with database("notification").connect() as connection:
            row = connection.execute(select(target).where(target.c.id == template_id, target.c.deleted_at.is_(None))).mappings().one_or_none()
        if not row:
            raise HTTPException(404, "Notification template not found")
        return dict(row)

    @router.put("/{template_id}")
    def revise(template_id: int, data: TemplateInput, user: int = Depends(actor_dependency), direct: bool = False):
        if direct:
            require_master_role(user, {"SUPER_ADMIN", "ADMIN"})
            return save_current_template(data, user, template_id)
        require_writer(user)
        return revise_template(template_id, data, user)

    class Decision(BaseModel):
        remarks: str | None = Field(default=None, max_length=1000)

    @router.delete("/{template_id}")
    def remove(template_id: int, data: Decision | None = None, user: int = Depends(actor_dependency)):
        require_writer(user)
        return delete_template(template_id, user, reason=data.remarks if data else None)

    @router.post("/{template_id}/approve")
    def approve(template_id: int, data: Decision, user: int = Depends(actor_dependency)):
        require_master_role(user, {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER"})
        return decide_template(template_id, user, True, data.remarks)

    @router.post("/{template_id}/reject")
    def reject(template_id: int, data: Decision, user: int = Depends(actor_dependency)):
        require_master_role(user, {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER"})
        if not data.remarks:
            raise HTTPException(422, "Rejection remarks are required")
        return decide_template(template_id, user, False, data.remarks)

    return router
