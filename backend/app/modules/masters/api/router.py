"""Admin and lookup APIs for reference masters."""
from datetime import date, datetime, timezone
import io
import json
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select

from app.modules.identity_org.public import require_master_role
from app.modules.masters.services.calendar_service import add_working_hours, is_working_day
from app.modules.masters.services.master_service import (
    _coerce, create_master, create_masters_bulk, delete_master, get_master, list_master, update_master,
)
from app.shared.db import database, table

WRITERS = {"SUPER_ADMIN", "ADMIN"}


def create_router(actor_dependency):
    router = APIRouter(prefix="/api/masters", tags=["Support Masters"])

    def authorize(user_id):
        require_master_role(user_id, WRITERS)

    @router.get("/pincode/{pincode}")
    def lookup_pincode(pincode: str, user: int = Depends(actor_dependency)):
        authorize(user)
        if len(pincode) != 6 or not pincode.isdigit():
            raise HTTPException(422, "Pincode must contain six digits")
        pins, cities, states = (table("masters", name) for name in ("pincodes", "cities", "states"))
        query = select(pins.c.id.label("pincode_id"), pins.c.pincode, pins.c.needs_review, cities.c.id.label("city_id"),
                       cities.c.name.label("city"), states.c.id.label("state_id"), states.c.name.label("state"),
                       states.c.code.label("state_code")).select_from(
            pins.join(cities, pins.c.city_id == cities.c.id).join(states, cities.c.state_id == states.c.id)
        ).where(pins.c.pincode == pincode, pins.c.deleted_at.is_(None), pins.c.status == "ACTIVE",
                cities.c.deleted_at.is_(None), states.c.deleted_at.is_(None))
        with database("masters").connect() as connection:
            row = connection.execute(query).mappings().one_or_none()
        if not row:
            raise HTTPException(404, "Pincode not found")
        return dict(row)

    @router.get("/calendar/is-working-day")
    def calendar_working_day(day: date, branch_id: int = Query(gt=0), user: int = Depends(actor_dependency)):
        authorize(user)
        return {"date": day, "branch_id": branch_id, "is_working_day": is_working_day(day, branch_id)}

    @router.get("/calendar/add-working-hours")
    def calendar_add_hours(start: datetime, hours: float = Query(ge=0), branch_id: int = Query(gt=0),
                           user: int = Depends(actor_dependency)):
        authorize(user)
        return {"result": add_working_hours(start, hours, branch_id)}

    @router.get("/audit-events")
    def audit_events(page: int = Query(default=1, ge=1), page_size: int = Query(default=50, ge=1, le=200),
                     entity: str | None = None, entity_id: int | None = Query(default=None, gt=0),
                     user: int = Depends(actor_dependency)):
        authorize(user)
        target = table("masters", "audit_events")
        predicates = []
        if entity is not None:
            predicates.append(target.c.entity == entity)
        if entity_id is not None:
            predicates.append(target.c.entity_id == entity_id)
        with database("masters").connect() as connection:
            total = connection.scalar(select(func.count()).select_from(target).where(*predicates)) or 0
            rows = connection.execute(select(target).where(*predicates).order_by(target.c.id.desc())
                                      .offset((page - 1) * page_size).limit(page_size)).mappings().all()
        return {"items": [dict(row) for row in rows], "total": total, "page": page, "page_size": page_size}

    @router.get("/bulk/{resource}/template.xlsx")
    def bulk_template(resource: str, user: int = Depends(actor_dependency)):
        authorize(user)
        if resource not in {"vendors", "pincodes"}:
            raise HTTPException(404, "Bulk upload is supported for vendors and pincodes")
        columns = ("vendor_type", "name", "contact_name", "mobile", "email", "gst_number", "pan_number",
                   "bank_account_number", "bank_ifsc", "city_ids", "branch_ids", "empanelment_status", "fee_schedule_json") if resource == "vendors" else ("pincode", "state", "city", "status")
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = resource.title()
        sheet.append(columns)
        sheet.freeze_panes = "A2"
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        return StreamingResponse(buffer, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                 headers={"Content-Disposition": f'attachment; filename="{resource}_template.xlsx"'})

    @router.post("/bulk/{resource}/dry-run")
    async def bulk_dry_run(resource: str, file: UploadFile = File(...), user: int = Depends(actor_dependency)):
        authorize(user)
        if resource not in {"vendors", "pincodes"}:
            raise HTTPException(404, "Bulk upload is supported for vendors and pincodes")
        try:
            workbook = load_workbook(io.BytesIO(await file.read()), read_only=True, data_only=True)
        except Exception as exc:
            raise HTTPException(422, "Upload a valid .xlsx workbook") from exc
        sheet = workbook.active
        rows = sheet.iter_rows(values_only=True)
        headers = [str(value).strip() if value is not None else "" for value in next(rows, ())]
        valid, errors = [], []
        with database("masters").connect() as connection:
            for row_number, raw in enumerate(rows, start=2):
                raw_data = dict(zip(headers, raw))
                if not any(value is not None for value in raw):
                    continue
                try:
                    if resource == "vendors":
                        payload = {
                            "vendor_type": raw_data.get("vendor_type"), "name": raw_data.get("name"),
                            "contact": {key: raw_data.get(key) for key in ("contact_name", "mobile", "email") if raw_data.get(key) is not None},
                            "gst_number": raw_data.get("gst_number"), "pan_number": raw_data.get("pan_number"),
                            "empanelment_status": raw_data.get("empanelment_status") or "PENDING",
                            "city_ids": [int(value) for value in str(raw_data.get("city_ids") or "").split(",") if value.strip()],
                            "branch_ids": [int(value) for value in str(raw_data.get("branch_ids") or "").split(",") if value.strip()],
                            "fee_schedule": json.loads(raw_data.get("fee_schedule_json") or "{}"), "needs_review": True,
                        }
                        if raw_data.get("bank_account_number"):
                            payload["bank_details"] = {"account_number": str(raw_data["bank_account_number"]), "ifsc": str(raw_data.get("bank_ifsc") or "")}
                    else:
                        state_name, city_name = str(raw_data.get("state") or "").strip(), str(raw_data.get("city") or "").strip()
                        states, cities = table("masters", "states"), table("masters", "cities")
                        city = connection.execute(select(cities.c.id).select_from(
                            cities.join(states, cities.c.state_id == states.c.id)
                        ).where(states.c.name.ilike(state_name), cities.c.name.ilike(city_name),
                                states.c.deleted_at.is_(None), cities.c.deleted_at.is_(None))).scalar_one_or_none()
                        if not city:
                            raise ValueError("State/city combination not found")
                        payload = {"pincode": str(raw_data.get("pincode") or ""), "city_id": city,
                                   "status": str(raw_data.get("status") or "ACTIVE").upper(), "needs_review": True}
                    _coerce(resource, payload)
                    if resource == "pincodes":
                        pins = table("masters", "pincodes")
                        duplicate = connection.execute(select(pins.c.id).where(
                            pins.c.pincode == payload["pincode"], pins.c.city_id == payload["city_id"],
                            pins.c.deleted_at.is_(None), pins.c.status == "ACTIVE")).first()
                        if duplicate:
                            raise ValueError("Pincode is already mapped to this city")
                    valid.append(payload)
                except Exception as exc:
                    detail = getattr(exc, "detail", str(exc))
                    errors.append({"row": row_number, "message": str(detail), "data": raw_data})
        batch_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        batch_table = table("masters", "bulk_imports")
        with database("masters").begin() as connection:
            connection.execute(batch_table.insert().values(batch_id=batch_id, resource=resource, rows_json=valid,
                errors_json=errors, created_by=user, created_at=now))
        return {"batch_id": batch_id, "resource": resource, "valid_rows": len(valid), "error_rows": len(errors),
                "errors": errors, "commit_allowed": bool(valid) and not errors}

    @router.post("/bulk/{resource}/commit")
    def bulk_commit(resource: str, batch_id: str, user: int = Depends(actor_dependency)):
        authorize(user)
        if resource not in {"vendors", "pincodes"}:
            raise HTTPException(404, "Bulk upload is supported for vendors and pincodes")
        batches = table("masters", "bulk_imports")
        with database("masters").connect() as connection:
            batch = connection.execute(select(batches).where(batches.c.batch_id == batch_id,
                batches.c.resource == resource, batches.c.created_by == user)).mappings().one_or_none()
        if not batch:
            raise HTTPException(404, "Dry-run batch not found")
        return create_masters_bulk(resource, batch["rows_json"], user, batch_id)

    @router.get("/{resource}")
    def list_resources(resource: str, search: str | None = None, page: int = Query(default=1, ge=1),
                       page_size: int = Query(default=50, ge=1, le=200), user: int = Depends(actor_dependency)):
        authorize(user)
        return list_master(resource, search, page, page_size)

    @router.post("/{resource}", status_code=201)
    def create_resource(resource: str, payload: dict, user: int = Depends(actor_dependency)):
        authorize(user)
        return create_master(resource, payload, user)

    @router.get("/{resource}/{record_id}")
    def get_resource(resource: str, record_id: int, user: int = Depends(actor_dependency)):
        authorize(user)
        return get_master(resource, record_id)

    @router.put("/{resource}/{record_id}")
    def update_resource(resource: str, record_id: int, payload: dict, user: int = Depends(actor_dependency)):
        authorize(user)
        return update_master(resource, record_id, payload, user)

    @router.delete("/{resource}/{record_id}")
    def delete_resource(resource: str, record_id: int, payload: dict | None = None, user: int = Depends(actor_dependency)):
        authorize(user)
        reason = (payload or {}).get("reason")
        if reason is not None and (not isinstance(reason, str) or len(reason.strip()) < 5):
            raise HTTPException(422, "Deletion reason must contain at least five characters")
        return delete_master(resource, record_id, user, reason=reason)

    return router
