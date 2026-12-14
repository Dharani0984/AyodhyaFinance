"""Versioning, maker-checker, audit and event-consumer logic."""
from datetime import datetime, timezone
import re

from fastapi import HTTPException
from sqlalchemy import select

from app.modules.notification.repositories.template_repository import list_templates, publish_audit, record_audit
from app.shared.db import database, table
from app.shared.events.contracts import NotificationRequestedV1


def _payload(data):
    values = data.model_dump()
    if values.get("effective_from") and values.get("effective_to") and values["effective_to"] < values["effective_from"]:
        raise HTTPException(422, "effective_to must be on or after effective_from")
    declared = set(values["variables"])
    referenced = set(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", values["body"]))
    if not referenced.issubset(declared):
        raise HTTPException(422, f"Template variables not declared: {', '.join(sorted(referenced - declared))}")
    values["template_code"] = values["template_code"].upper()
    values["channel"] = values["channel"].upper()
    values["language"] = values["language"].title()
    values["metadata_json"] = values.pop("metadata")
    return values


def list_master_templates(search, channel, event_name, page, page_size):
    return list_templates(search, channel, event_name, page, page_size)


def create_template(data, maker_id):
    values = _payload(data)
    target = table("notification", "templates")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    values.update(version=1, approval_status="DRAFT_PENDING_APPROVAL", maker_id=maker_id, status="ACTIVE",
                  created_at=now, updated_at=now)
    with database("notification").begin() as connection:
        duplicate = connection.execute(select(target.c.id).where(target.c.template_code == values["template_code"],
            target.c.version == 1)).first()
        if duplicate:
            raise HTTPException(409, "Template code already exists; revise the existing template instead")
        result = connection.execute(target.insert().values(**values))
        template_id = result.inserted_primary_key[0]
        event = record_audit(connection, template_id, "CREATE", maker_id, {"template_code": values["template_code"], "version": 1})
        output = dict(connection.execute(select(target).where(target.c.id == template_id)).mappings().one())
    publish_audit(event)
    return output


def revise_template(template_id, data, maker_id):
    values = _payload(data)
    target = table("notification", "templates")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("notification").begin() as connection:
        current = connection.execute(select(target).where(target.c.id == template_id, target.c.deleted_at.is_(None))).mappings().one_or_none()
        if current is None:
            raise HTTPException(404, "Notification template not found")
        if values["template_code"] != current["template_code"]:
            raise HTTPException(422, "template_code cannot change when creating a new version")
        version = connection.scalar(select(target.c.version).where(target.c.template_code == current["template_code"])
                                    .order_by(target.c.version.desc()).limit(1)) + 1
        values.update(version=version, approval_status="DRAFT_PENDING_APPROVAL", maker_id=maker_id, status="ACTIVE",
                      created_at=now, updated_at=now)
        result = connection.execute(target.insert().values(**values))
        new_id = result.inserted_primary_key[0]
        event = record_audit(connection, new_id, "CREATE_VERSION", maker_id,
                              {"template_code": values["template_code"], "version": version, "revised_from": template_id})
        output = dict(connection.execute(select(target).where(target.c.id == new_id)).mappings().one())
    publish_audit(event)
    return output


def delete_template(template_id, actor_id, reason=None):
    target = table("notification", "templates")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("notification").begin() as connection:
        result = connection.execute(target.update().where(target.c.id == template_id, target.c.deleted_at.is_(None))
                                    .values(status="INACTIVE", deleted_at=now, updated_at=now))
        if not result.rowcount:
            raise HTTPException(404, "Notification template not found")
        event = record_audit(connection, template_id, "SOFT_DELETE", actor_id, {"reason": reason} if reason else {})
    publish_audit(event)
    return {"id": template_id, "status": "DELETED"}


def decide_template(template_id, checker_id, approved, remarks=None):
    target = table("notification", "templates")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("notification").begin() as connection:
        current = connection.execute(select(target).where(target.c.id == template_id, target.c.deleted_at.is_(None))).mappings().one_or_none()
        if current is None:
            raise HTTPException(404, "Notification template not found")
        if current["maker_id"] == checker_id:
            raise HTTPException(403, "Maker cannot approve or reject their own template")
        if current["approval_status"] != "DRAFT_PENDING_APPROVAL":
            raise HTTPException(409, "Only pending templates can be approved or rejected")
        if approved and current["effective_to"] and current["effective_from"] and current["effective_to"] < current["effective_from"]:
            raise HTTPException(422, "Template effective dates are invalid")
        status = "APPROVED" if approved else "REJECTED"
        connection.execute(target.update().where(target.c.id == template_id).values(
            approval_status=status, checker_id=checker_id, checker_remarks=remarks, updated_at=now))
        event = record_audit(connection, template_id, status, checker_id, {"remarks": remarks})
        output = dict(connection.execute(select(target).where(target.c.id == template_id)).mappings().one())
    publish_audit(event)
    return output


def consume_notification_requested(event: NotificationRequestedV1):
    """Accept a notification event and queue a rendered payload; no provider I/O is done here."""
    templates = table("notification", "templates")
    deliveries = table("notification", "deliveries")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("notification").begin() as connection:
        existing = connection.execute(select(deliveries.c.id).where(deliveries.c.event_id == event.event_id)).scalar_one_or_none()
        if existing:
            return existing
        candidates = connection.execute(select(templates).where(
            templates.c.event_name == event.event_name, templates.c.channel == event.channel.upper(),
            templates.c.language == event.language.title(), templates.c.approval_status == "APPROVED",
            templates.c.status == "ACTIVE", templates.c.deleted_at.is_(None),
        ).order_by(templates.c.version.desc())).mappings().all()
        selected = next((row for row in candidates if
            (row["effective_from"] is None or row["effective_from"] <= now.date()) and
            (row["effective_to"] is None or row["effective_to"] >= now.date())), None)
        rendered = None
        status = "NO_APPROVED_TEMPLATE"
        if selected:
            try:
                safe_variables = dict(event.variables)
                for key in tuple(safe_variables):
                    if any(marker in key.lower() for marker in ("otp", "password", "token", "secret", "account", "pin")):
                        safe_variables[key] = "[REDACTED]"
                rendered = selected["body"].format_map(safe_variables)
                status = "QUEUED_MOCK"
            except KeyError:
                status = "TEMPLATE_VARIABLE_MISSING"
        result = connection.execute(deliveries.insert().values(
            event_id=event.model_dump().get("event_id") or f"{event.event_name}:{event.recipient}:{now.isoformat()}",
            event_name=event.event_name, recipient=event.recipient, channel=event.channel.upper(),
            language=event.language.title(), template_id=selected["id"] if selected else None,
            rendered_content=rendered, status=status, received_at=now,
        ))
        return result.inserted_primary_key[0]
