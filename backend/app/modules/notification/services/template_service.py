"""Versioning, maker-checker, audit and event-consumer logic."""
from datetime import UTC, datetime, timezone
import re
from string import Formatter

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.modules.notification.repositories.template_repository import current_templates, list_templates, publish_audit, record_audit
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


def list_master_templates(search, channel, event_name, page, page_size, current_only=False):
    return list_templates(search, channel, event_name, page, page_size, current_only)


def save_current_template(data, actor_id, template_id=None):
    """Publish an immutable revision after explicit administrator validation."""
    values = _payload(data)
    reason = values.pop("change_reason", None)
    status = values.pop("current_status", None) or "ACTIVE"
    if not reason or len(reason.strip()) < 5:
        raise HTTPException(422, "Enter a change reason of at least five characters")
    for content in (values["body"], values.get("subject") or ""):
        try:
            for _, field, spec, conversion in Formatter().parse(content):
                if field is not None and (field not in values["variables"] or spec or conversion
                        or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", field)):
                    raise ValueError()
        except ValueError as exc:
            raise HTTPException(422, "Use declared simple placeholders, for example {customer_name}") from exc
    target = table("notification", "templates")
    now = datetime.now(UTC).replace(tzinfo=None)
    with database("notification").begin() as connection:
        rows = connection.execute(select(target).where(target.c.template_code == values["template_code"])
            .order_by(target.c.version.desc()).with_for_update()).mappings().all()
        current = next(iter(current_templates([row for row in rows if row["deleted_at"] is None],
            now.date(), include_unpublished=True)), None)
        if template_id is None and rows:
            raise HTTPException(409, "Template code already exists; open the current template")
        if template_id is not None and (not current or current["id"] != template_id):
            raise HTTPException(409, "Template changed since you opened it. Refresh and open the current record.")
        version = rows[0]["version"] + 1 if rows else 1
        values.update(version=version, approval_status="APPROVED", maker_id=actor_id, checker_id=actor_id,
                      checker_remarks=reason.strip(), status=status, effective_from=now.date(), effective_to=None,
                      created_at=now, updated_at=now)
        try:
            result = connection.execute(target.insert().values(**values))
        except IntegrityError as exc:
            raise HTTPException(409, "Template changed. Refresh and retry.") from exc
        output = dict(connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one())
        event = record_audit(connection, output["id"], "SAVE_CURRENT", actor_id,
            jsonable_encoder({"old_value": dict(current) if current else None, "new_value": output, "reason": reason.strip()}))
    publish_audit(event)
    return output


def create_template(data, maker_id):
    values = _payload(data)
    values.pop("change_reason", None)
    values.pop("current_status", None)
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
    values.pop("change_reason", None)
    values.pop("current_status", None)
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
            templates.c.approval_status == "APPROVED", templates.c.deleted_at.is_(None),
        )).mappings().all()
        current = current_templates(candidates, now.date())
        selected = next((row for row in sorted(current, key=lambda row: (-row["version"], row["id"]))
            if row["status"] == "ACTIVE" and row["event_name"] == event.event_name
            and row["channel"] == event.channel.upper() and row["language"] == event.language.title()), None)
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
            except (KeyError, ValueError, AttributeError, IndexError):
                status = "TEMPLATE_VARIABLE_MISSING"
        result = connection.execute(deliveries.insert().values(
            event_id=event.model_dump().get("event_id") or f"{event.event_name}:{event.recipient}:{now.isoformat()}",
            event_name=event.event_name, recipient=event.recipient, channel=event.channel.upper(),
            language=event.language.title(), template_id=selected["id"] if selected else None,
            rendered_content=rendered, status=status, received_at=now,
        ))
        return result.inserted_primary_key[0]
