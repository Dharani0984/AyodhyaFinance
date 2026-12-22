"""Validation, encryption, CRUD and audit behavior for reference masters."""
from datetime import date, datetime, time, timezone
import json
import os
import re
import uuid

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from app.modules.masters.repositories.master_repository import audit, list_records
from app.shared.db import database, table
from app.shared.events.bus import event_bus
from app.shared.events.contracts import MASTERS_AUDIT_RECORDED, MASTERS_AUDIT_RECORDED_VERSION, MasterAuditRecordedV1
from app.shared.events.contracts import AuditEventV1, AUDIT_EVENT_RECORDED, AUDIT_EVENT_RECORDED_VERSION


RESOURCE_FIELDS = {
    "vendors": {"vendor_type", "name", "contact", "gst_number", "pan_number", "bank_details", "city_ids", "branch_ids", "empanelment_status", "empanelment_from", "empanelment_to", "fee_schedule", "effective_from", "effective_to", "status", "needs_review"},
    "banks": {"name", "ifsc_prefix", "effective_from", "effective_to", "status", "needs_review"},
    "lenders": {"name", "lender_type", "agreement_from", "agreement_to", "effective_from", "effective_to", "status", "needs_review"},
    "states": {"code", "name", "effective_from", "effective_to", "status", "needs_review"},
    "cities": {"state_id", "code", "name", "effective_from", "effective_to", "status", "needs_review"},
    "pincodes": {"pincode", "city_id", "effective_from", "effective_to", "status", "needs_review"},
    "branch_serviceability": {"branch_id", "pincode_id", "effective_from", "effective_to", "status", "needs_review"},
    "reason_codes": {"code", "reason_type", "text", "stage", "effective_from", "effective_to", "status", "needs_review"},
    "holidays": {"name", "holiday_date", "scope", "state_id", "branch_id", "source", "effective_from", "effective_to", "status", "needs_review"},
    "weekly_offs": {"scope", "state_id", "branch_id", "weekday", "week_of_month", "effective_from", "effective_to", "status", "needs_review"},
    "working_hours": {"scope", "state_id", "branch_id", "opens_at", "closes_at", "effective_from", "effective_to", "status", "needs_review"},
}
REQUIRED = {
    "vendors": ("vendor_type", "name"), "banks": ("name", "ifsc_prefix"), "lenders": ("name", "lender_type"),
    "states": ("code", "name"), "cities": ("state_id", "name"), "pincodes": ("pincode", "city_id"),
    "branch_serviceability": ("branch_id", "pincode_id"), "reason_codes": ("code", "reason_type", "text"),
    "holidays": ("name", "holiday_date", "scope"), "weekly_offs": ("scope", "weekday"),
    "working_hours": ("scope", "opens_at", "closes_at"),
}
ENUMS = {
    "vendor_type": {"VALUER", "ADVOCATE", "DEALER", "APPRAISER", "FIELD_AGENT"},
    "empanelment_status": {"PENDING", "ACTIVE", "SUSPENDED", "EXPIRED"},
    "lender_type": {"CO_LENDER", "PARTNER", "BANK", "NBFC", "OTHER"},
    "reason_type": {"REJECTION", "DEVIATION", "QUERY", "HOLD", "CANCELLATION", "DUPLICATE_OVERRIDE",
                    "DOCUMENT_REJECTION", "KYC_OVERRIDE"},
    "scope": {"NATIONAL", "STATE", "BRANCH"},
    "status": {"ACTIVE", "INACTIVE"},
}
DATE_FIELDS = {"effective_from", "effective_to", "empanelment_from", "empanelment_to", "agreement_from", "agreement_to", "holiday_date"}
TIME_FIELDS = {"opens_at", "closes_at"}


def _encrypter():
    key = os.getenv("MASTER_ENCRYPTION_KEY")
    if not key:
        raise HTTPException(503, "MASTER_ENCRYPTION_KEY is required for vendor bank details")
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise HTTPException(503, "MASTER_ENCRYPTION_KEY must be a valid Fernet key") from exc


def _validate_date_ranges(values):
    for start_key, end_key in (("effective_from", "effective_to"),
                               ("empanelment_from", "empanelment_to"),
                               ("agreement_from", "agreement_to")):
        start, end = values.get(start_key), values.get(end_key)
        if start is not None and end is not None and end < start:
            raise HTTPException(422, f"{end_key} must be on or after {start_key}")


def _coerce(resource, data, partial=False):
    if resource not in RESOURCE_FIELDS:
        raise HTTPException(404, "Master not found")
    unknown = set(data) - RESOURCE_FIELDS[resource]
    if unknown:
        raise HTTPException(422, f"Unsupported fields: {', '.join(sorted(unknown))}")
    if not partial:
        missing = [key for key in REQUIRED[resource] if data.get(key) in (None, "")]
        if missing:
            raise HTTPException(422, f"Required fields missing: {', '.join(missing)}")
    values = dict(data)
    for key in DATE_FIELDS.intersection(values):
        value = values[key]
        if isinstance(value, str):
            value = value.strip()
            if value:
                try:
                    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                        raise ValueError("Expected YYYY-MM-DD")
                    value = date.fromisoformat(value)
                except ValueError as exc:
                    raise HTTPException(422, f"{key} must be an ISO date (YYYY-MM-DD)") from exc
            else:
                value = None
        if value is None:
            if key in REQUIRED[resource]:
                raise HTTPException(422, f"{key} is required")
        elif not isinstance(value, date) or isinstance(value, datetime):
            raise HTTPException(422, f"{key} must be an ISO date (YYYY-MM-DD)")
        values[key] = value
    for key in TIME_FIELDS.intersection(values):
        value = values[key]
        if isinstance(value, str):
            try:
                values[key] = time.fromisoformat(value)
            except ValueError as exc:
                raise HTTPException(422, f"{key} must use HH:MM format") from exc
    _validate_date_ranges(values)
    for key, allowed in ENUMS.items():
        if key in values:
            values[key] = str(values[key]).upper()
            if values[key] not in allowed:
                raise HTTPException(422, f"Invalid {key}; allowed values: {', '.join(sorted(allowed))}")
    if "ifsc_prefix" in values:
        values["ifsc_prefix"] = str(values["ifsc_prefix"]).upper()
        if len(values["ifsc_prefix"]) != 4 or not values["ifsc_prefix"].isalpha():
            raise HTTPException(422, "IFSC prefix must contain exactly four letters")
    if "pincode" in values and (len(str(values["pincode"])) != 6 or not str(values["pincode"]).isdigit()):
        raise HTTPException(422, "Pincode must contain six digits")
    if values.get("pan_number"):
        values["pan_number"] = str(values["pan_number"]).upper()
        if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", values["pan_number"]):
            raise HTTPException(422, "PAN must use the standard 10-character format")
    if values.get("gst_number"):
        values["gst_number"] = str(values["gst_number"]).upper()
        if not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]", values["gst_number"]):
            raise HTTPException(422, "GSTIN must use the standard 15-character format")
    if "weekday" in values and not 0 <= int(values["weekday"]) <= 6:
        raise HTTPException(422, "weekday must be between 0 (Monday) and 6 (Sunday)")
    if values.get("week_of_month") is not None and not 1 <= int(values["week_of_month"]) <= 5:
        raise HTTPException(422, "week_of_month must be between 1 and 5")
    if values.get("scope") == "STATE" and not values.get("state_id"):
        raise HTTPException(422, "state_id is required for state-scoped records")
    if values.get("scope") == "BRANCH" and not values.get("branch_id"):
        raise HTTPException(422, "branch_id is required for branch-scoped records")
    if resource == "working_hours" and values.get("opens_at") and values.get("closes_at") and values["closes_at"] <= values["opens_at"]:
        raise HTTPException(422, "closes_at must be later than opens_at")
    return values


def _mask_vendor(row):
    result = dict(row)
    encrypted = result.pop("bank_details_encrypted", None)
    if encrypted:
        try:
            raw = json.loads(_encrypter().decrypt(encrypted.encode()).decode())
            account = str(raw.get("account_number", ""))
            result["bank_details_masked"] = {"account_number": ("*" * max(0, len(account) - 4)) + account[-4:]}
            if raw.get("ifsc"):
                result["bank_details_masked"]["ifsc"] = raw["ifsc"][:4] + "****"
        except Exception:
            result["bank_details_masked"] = {"account_number": "****"}
    else:
        result["bank_details_masked"] = None
    return result


def _record_audit(connection, resource, record_id, action, actor_id, payload, old_value=None, new_value=None):
    event_id = str(uuid.uuid4())
    occurred_at = datetime.now(timezone.utc).replace(tzinfo=None)
    audit(connection, resource, record_id, action, actor_id,
          jsonable_encoder({**payload, "old_value": old_value, "new_value": new_value}), event_id, occurred_at)
    return MasterAuditRecordedV1(event_id=event_id, entity=resource, entity_id=record_id,
        action=action, actor_id=actor_id, occurred_at=occurred_at.isoformat(),
        old_value=old_value, new_value=new_value if new_value is not None else payload)


def _emit(event):
    event_bus.publish(MASTERS_AUDIT_RECORDED, MASTERS_AUDIT_RECORDED_VERSION, event)
    event_bus.publish(AUDIT_EVENT_RECORDED, AUDIT_EVENT_RECORDED_VERSION, AuditEventV1(
        event_id=event.event_id, actor_id=event.actor_id, actor_name=event.actor_name or f"Employee {event.actor_id}",
        actor_role=event.actor_role, branch_id=event.branch_id, occurred_at=event.occurred_at or datetime.now(timezone.utc).isoformat(),
        module="masters", entity=event.entity, entity_id=str(event.entity_id), action=event.action,
        old_value=jsonable_encoder(event.old_value), new_value=jsonable_encoder(event.new_value), ip_address=event.ip_address,
        request_id=event.request_id, reason=event.reason))


def _resolve_vendor_mappings(connection, vendor_id, values, actor_id, stamp):
    for collection, resource, foreign_key in (("branch_ids", "vendor_branches", "branch_id"), ("city_ids", "vendor_cities", "city_id")):
        if collection not in values:
            continue
        target = table("masters", resource)
        connection.execute(target.update().where(target.c.vendor_id == vendor_id, target.c.deleted_at.is_(None))
                           .values(deleted_at=stamp, status="INACTIVE", updated_at=stamp, updated_by=actor_id))
        for mapping_id in sorted(set(int(value) for value in values[collection])):
            connection.execute(target.insert().values(vendor_id=vendor_id, **{foreign_key: mapping_id},
                                status="ACTIVE", created_by=actor_id, updated_by=actor_id,
                                created_at=stamp, updated_at=stamp))


def _vendor_mapping_ids(connection, vendor_id, resource, key):
    target = table("masters", resource)
    return connection.execute(select(target.c[key]).where(target.c.vendor_id == vendor_id,
                       target.c.deleted_at.is_(None), target.c.status == "ACTIVE")).scalars().all()


def _serialize(connection, resource, row):
    result = _mask_vendor(row) if resource == "vendors" else dict(row)
    if resource == "vendors":
        result["branch_ids"] = _vendor_mapping_ids(connection, result["id"], "vendor_branches", "branch_id")
        result["city_ids"] = _vendor_mapping_ids(connection, result["id"], "vendor_cities", "city_id")
    return result


def list_master(resource, search, page, page_size):
    if resource not in RESOURCE_FIELDS:
        raise HTTPException(404, "Master not found")
    rows, total = list_records(resource, search, page, page_size)
    if resource == "vendors":
        with database("masters").connect() as connection:
            rows = [_serialize(connection, resource, row) for row in rows]
    return {"items": rows, "total": total, "page": page, "page_size": page_size}


def get_master(resource, record_id):
    if resource not in RESOURCE_FIELDS:
        raise HTTPException(404, "Master not found")
    target = table("masters", resource)
    with database("masters").connect() as connection:
        row = connection.execute(select(target).where(target.c.id == record_id, target.c.deleted_at.is_(None))).mappings().one_or_none()
        if row is None:
            raise HTTPException(404, "Master record not found")
        return _serialize(connection, resource, row)


def _insert_master(connection, resource, data, actor_id, now):
    values = _coerce(resource, data)
    if resource == "vendors":
        bank = values.pop("bank_details", None)
        city_ids, branch_ids = values.pop("city_ids", []), values.pop("branch_ids", [])
        values["contact"] = values.get("contact") or {}
        values["fee_schedule"] = values.get("fee_schedule") or {}
        values["bank_details_encrypted"] = _encrypter().encrypt(json.dumps(bank).encode()).decode() if bank else None
    else:
        city_ids = branch_ids = []
    target = table("masters", resource)
    if resource == "pincodes":
        duplicate = connection.execute(select(target.c.id).where(target.c.pincode == values["pincode"],
            target.c.city_id == values["city_id"], target.c.deleted_at.is_(None), target.c.status == "ACTIVE")).first()
        if duplicate:
            raise HTTPException(409, "This pincode is already mapped to the selected city")
    values.update(created_by=actor_id, updated_by=actor_id, created_at=now, updated_at=now)
    result = connection.execute(target.insert().values(**values))
    record_id = result.inserted_primary_key[0]
    if resource == "vendors":
        _resolve_vendor_mappings(connection, record_id, {"city_ids": city_ids, "branch_ids": branch_ids}, actor_id, now)
    row = connection.execute(select(target).where(target.c.id == record_id)).mappings().one()
    output = _serialize(connection, resource, row)
    event = _record_audit(connection, resource, record_id, "CREATE", actor_id, {"fields": sorted(data)},
                          new_value=output)
    return output, event


def create_master(resource, data, actor_id):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("masters").begin() as connection:
        output, event = _insert_master(connection, resource, data, actor_id, now)
    _emit(event)
    return output


def create_masters_bulk(resource, rows, actor_id, batch_id):
    if resource not in RESOURCE_FIELDS:
        raise HTTPException(404, "Master not found")
    target = table("masters", resource)
    batches = table("masters", "bulk_imports")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    events, output = [], []
    with database("masters").begin() as connection:
        batch = connection.execute(select(batches).where(batches.c.batch_id == batch_id,
            batches.c.resource == resource, batches.c.created_by == actor_id)).mappings().one_or_none()
        if not batch:
            raise HTTPException(404, "Dry-run batch not found")
        if batch["committed_at"]:
            raise HTTPException(409, "This batch has already been committed")
        if batch["errors_json"]:
            raise HTTPException(422, detail={"message": "Resolve row errors and upload a corrected workbook", "errors": batch["errors_json"]})
        if not rows:
            raise HTTPException(422, "Batch has no valid rows")
        for row in rows:
            item, event = _insert_master(connection, resource, row, actor_id, now)
            output.append(item)
            events.append(event)
        connection.execute(batches.update().where(batches.c.batch_id == batch_id).values(committed_at=now))
    for event in events:
        _emit(event)
    return {"batch_id": batch_id, "created": len(output), "items": output}


def update_master(resource, record_id, data, actor_id):
    values = _coerce(resource, data, partial=True)
    if resource == "vendors":
        bank_supplied = "bank_details" in values
        bank = values.pop("bank_details", None)
        if bank_supplied:
            values["bank_details_encrypted"] = _encrypter().encrypt(json.dumps(bank).encode()).decode() if bank else None
        mappings = {key: values.pop(key) for key in ("city_ids", "branch_ids") if key in values}
    else:
        mappings = {}
    target = table("masters", resource)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    values.update(updated_by=actor_id, updated_at=now)
    with database("masters").begin() as connection:
        current = connection.execute(select(target).where(target.c.id == record_id, target.c.deleted_at.is_(None)).with_for_update()).mappings().one_or_none()
        if current is None:
            raise HTTPException(404, "Master record not found")
        # Validate the merged dates, including the unchanged endpoint of a partial update.
        _validate_date_ranges({**current, **values})
        if resource == "pincodes" and ("pincode" in values or "city_id" in values):
            candidate_pin = values.get("pincode", current["pincode"])
            candidate_city = values.get("city_id", current["city_id"])
            duplicate = connection.execute(select(target.c.id).where(target.c.pincode == candidate_pin,
                target.c.city_id == candidate_city, target.c.id != record_id,
                target.c.deleted_at.is_(None), target.c.status == "ACTIVE")).first()
            if duplicate:
                raise HTTPException(409, "This pincode is already mapped to the selected city")
        before = _serialize(connection, resource, current)
        connection.execute(target.update().where(target.c.id == record_id).values(**values))
        if resource == "vendors" and mappings:
            _resolve_vendor_mappings(connection, record_id, mappings, actor_id, now)
        row = connection.execute(select(target).where(target.c.id == record_id)).mappings().one()
        output = _serialize(connection, resource, row)
        event = _record_audit(connection, resource, record_id, "UPDATE", actor_id,
                              {"fields": sorted(data)}, before, output)
    _emit(event)
    return output


def delete_master(resource, record_id, actor_id, reason=None):
    if resource not in RESOURCE_FIELDS:
        raise HTTPException(404, "Master not found")
    target = table("masters", resource)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("masters").begin() as connection:
        current = connection.execute(select(target).where(target.c.id == record_id,
            target.c.deleted_at.is_(None)).with_for_update()).mappings().one_or_none()
        if current is None:
            raise HTTPException(404, "Master record not found")
        before = _serialize(connection, resource, current)
        connection.execute(target.update().where(target.c.id == record_id)
                           .values(deleted_at=now, status="INACTIVE", updated_by=actor_id, updated_at=now))
        row = connection.execute(select(target).where(target.c.id == record_id)).mappings().one()
        event = _record_audit(connection, resource, record_id, "SOFT_DELETE", actor_id,
                              {"reason": reason} if reason else {}, before, _serialize(connection, resource, row))
    _emit(event)
    return {"id": record_id, "status": "DELETED"}
