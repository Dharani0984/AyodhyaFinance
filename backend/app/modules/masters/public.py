"""Supported integration surface for reference-data reads and calendar helpers."""
from sqlalchemy import select

from app.modules.masters.services.calendar_service import add_working_hours, is_working_day, working_hours_between
from app.shared.db import database, table


def get_city_by_pincode(pincode: str):
    pins, cities, states = (table("masters", name) for name in ("pincodes", "cities", "states"))
    query = select(pins.c.id.label("pincode_id"), pins.c.pincode, cities.c.id.label("city_id"),
                   cities.c.name.label("city"), states.c.id.label("state_id"), states.c.code.label("state_code"),
                   states.c.name.label("state"), pins.c.needs_review).select_from(
        pins.join(cities, pins.c.city_id == cities.c.id).join(states, cities.c.state_id == states.c.id)
    ).where(pins.c.pincode == pincode, pins.c.deleted_at.is_(None), pins.c.status == "ACTIVE",
            cities.c.deleted_at.is_(None), states.c.deleted_at.is_(None))
    with database("masters").connect() as connection:
        row = connection.execute(query).mappings().one_or_none()
    return dict(row) if row else None


def get_bank_by_ifsc(ifsc: str):
    banks = table("masters", "banks")
    with database("masters").connect() as connection:
        row = connection.execute(select(banks).where(banks.c.ifsc_prefix == ifsc[:4].upper(),
            banks.c.deleted_at.is_(None), banks.c.status == "ACTIVE")).mappings().first()
    return dict(row) if row else None


def list_reason_codes(reason_type: str, stage: str | None = None):
    reasons = table("masters", "reason_codes")
    query = select(reasons).where(reasons.c.reason_type == reason_type.upper(),
        reasons.c.deleted_at.is_(None), reasons.c.status == "ACTIVE")
    if stage is not None:
        query = query.where(reasons.c.stage == stage)
    with database("masters").connect() as connection:
        rows = connection.execute(query.order_by(reasons.c.code)).mappings().all()
    return [dict(row) for row in rows]


def get_reason_code(code: str, reason_type: str, stage: str | None = None):
    reasons = table("masters", "reason_codes")
    query = select(reasons).where(reasons.c.code == code, reasons.c.reason_type == reason_type.upper(),
        reasons.c.deleted_at.is_(None), reasons.c.status == "ACTIVE")
    if stage is not None:
        query = query.where(reasons.c.stage == stage)
    with database("masters").connect() as connection:
        row = connection.execute(query).mappings().first()
    return dict(row) if row else None


def list_workflow_templates(template_type: str, product_code: str | None = None):
    templates = table("masters", "workflow_templates")
    query = select(templates).where(templates.c.template_type == template_type.upper(),
        templates.c.status == "ACTIVE", templates.c.deleted_at.is_(None))
    if product_code is not None:
        query = query.where((templates.c.product_code == product_code) | templates.c.product_code.is_(None))
    with database("masters").connect() as connection:
        rows = connection.execute(query.order_by(templates.c.sort_order, templates.c.code)).mappings().all()
    return [dict(row) for row in rows]


def get_vendor(vendor_id: int):
    vendors = table("masters", "vendors")
    with database("masters").connect() as connection:
        row = connection.execute(select(vendors).where(vendors.c.id == vendor_id, vendors.c.deleted_at.is_(None),
            vendors.c.status == "ACTIVE")).mappings().one_or_none()
    if not row:
        return None
    result = dict(row)
    result.pop("bank_details_encrypted", None)
    return result


def get_lender(lender_id: int):
    lenders = table("masters", "lenders")
    with database("masters").connect() as connection:
        row = connection.execute(select(lenders).where(lenders.c.id == lender_id, lenders.c.deleted_at.is_(None),
            lenders.c.status == "ACTIVE")).mappings().one_or_none()
    return dict(row) if row else None


def create_router(actor_dependency):
    from app.modules.masters.api.router import create_router as build_router
    return build_router(actor_dependency)


__all__ = ["working_hours_between", "add_working_hours", "create_router", "get_bank_by_ifsc", "get_city_by_pincode", "list_workflow_templates",
           "get_lender", "get_reason_code", "get_vendor", "is_working_day", "list_reason_codes"]
