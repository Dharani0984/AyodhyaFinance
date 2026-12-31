"""Append-only audit and pending-change persistence."""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import and_, func, select
from fastapi.encoders import jsonable_encoder

from app.shared.db import database, table


def record_event(event):
    target = table("audit", "events")
    values = event.model_dump()
    values["occurred_at"] = datetime.fromisoformat(values["occurred_at"].replace("Z", "+00:00")).replace(tzinfo=None)
    with database("audit").begin() as connection:
        existing = connection.scalar(select(target.c.id).where(target.c.event_id == values["event_id"]))
        if existing:
            return existing
        result = connection.execute(target.insert().values(**values))
        return result.inserted_primary_key[0]


def create_pending_change(module, entity, entity_id, operation, maker_id, maker_name, maker_role, branch_id,
                          old_value, new_value, request_data, approval_url, reason):
    target = table("audit", "pending_changes")
    values = dict(request_id=str(uuid4()), module=module, entity=entity, entity_id=str(entity_id) if entity_id is not None else None,
        operation=operation, maker_id=maker_id, maker_name=maker_name, maker_role=maker_role, branch_id=branch_id,
        # Database snapshots include date, datetime and Decimal values. Encode
        # only JSON columns, preserving the typed relational fields.
        old_value=jsonable_encoder(old_value), new_value=jsonable_encoder(new_value),
        request_data=jsonable_encoder(request_data), approval_url=approval_url,
        status="PENDING", reason=reason, created_at=datetime.now(timezone.utc).replace(tzinfo=None))
    with database("audit").begin() as connection:
        result = connection.execute(target.insert().values(**values))
        row = connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one()
    return dict(row)


def get_pending_change(change_id):
    target = table("audit", "pending_changes")
    with database("audit").connect() as connection:
        row = connection.execute(select(target).where(target.c.id == change_id)).mappings().one_or_none()
    return dict(row) if row else None


def decide_pending_change(change_id, checker_id, checker_role, approved, reason):
    target = table("audit", "pending_changes")
    with database("audit").begin() as connection:
        row = connection.execute(select(target).where(target.c.id == change_id).with_for_update()).mappings().one_or_none()
        if row is None:
            return None
        if row["status"] != "PENDING":
            raise ValueError("Pending change has already been decided")
        if row["maker_id"] == checker_id:
            raise PermissionError("Maker and checker must be different employees")
        status = "APPROVED" if approved else "REJECTED"
        connection.execute(target.update().where(target.c.id == change_id, target.c.status == "PENDING").values(
            status=status, checker_id=checker_id, checker_role=checker_role, reason=reason,
            decided_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        updated = connection.execute(select(target).where(target.c.id == change_id)).mappings().one()
    return dict(updated)


def list_pending_changes(filters, page, page_size):
    target = table("audit", "pending_changes")
    conditions = [target.c.status == "PENDING"]
    for key in ("module", "entity", "entity_id", "approval_url"):
        if filters.get(key) is not None:
            conditions.append(target.c[key] == filters[key])
    query = select(target).where(and_(*conditions))
    with database("audit").connect() as connection:
        total = connection.scalar(select(func.count()).select_from(target).where(and_(*conditions))) or 0
        rows = connection.execute(query.order_by(target.c.created_at).offset((page - 1) * page_size).limit(page_size)).mappings().all()
    return [dict(row) for row in rows], total


def query_events(filters, page=None, page_size=None):
    target = table("audit", "events")
    conditions = []
    for key, column in (("user_id", target.c.actor_id), ("branch_id", target.c.branch_id), ("module", target.c.module), ("entity", target.c.entity), ("entity_id", target.c.entity_id), ("action", target.c.action)):
        if filters.get(key) is not None:
            conditions.append(column == filters[key])
    if filters.get("date_from"):
        conditions.append(target.c.occurred_at >= filters["date_from"])
    if filters.get("date_to"):
        conditions.append(target.c.occurred_at < filters["date_to"])
    where = and_(*conditions) if conditions else True
    with database("audit").connect() as connection:
        total = connection.scalar(select(func.count()).select_from(target).where(where)) or 0
        query = select(target).where(where).order_by(target.c.occurred_at.desc(), target.c.id.desc())
        if page is not None:
            query = query.offset((page - 1) * page_size).limit(page_size)
        rows = connection.execute(query).mappings().all()
    return [dict(row) for row in rows], total
