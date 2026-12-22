"""Policy-master API and versioned maker-checker service."""

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from app.modules.audit.public import make_event, publish_event
from app.modules.product_policy.public import publish_snapshot


DRAFT = "DRAFT_PENDING_APPROVAL"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
SUPERSEDED = "SUPERSEDED"
MAKER_ROLES = {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER"}
APPROVER_ROLES = {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER"}
MASTER_ADMINS = {"SUPER_ADMIN", "ADMIN"}


class PolicyDraftInput(BaseModel):
    product_code: str = Field(min_length=2, max_length=40, pattern="^[A-Z][A-Z0-9_]*$")
    policy_key: str = Field(min_length=2, max_length=80, pattern="^[a-z][a-z0-9_]*$")
    policy_value: object
    description: str = Field(min_length=2, max_length=255)
    effective_from: date = Field(default_factory=date.today)
    effective_to: date | None = None
    change_reason: str = Field(min_length=5, max_length=500)


class PolicyUpdateInput(BaseModel):
    policy_value: object
    description: str = Field(min_length=2, max_length=255)
    effective_from: date = Field(default_factory=date.today)
    effective_to: date | None = None
    change_reason: str = Field(min_length=5, max_length=500)


class PolicyDecisionInput(BaseModel):
    remarks: str = Field(default="", max_length=500)
    effective_from: date | None = None
    effective_to: date | None = None


def validate_current_value(key, value):
    """Validate direct saves before publishing a value consumed by lending."""
    raw = value.get("value", value) if isinstance(value, dict) else value

    def number(item, label, minimum=0, maximum=None):
        try:
            numeric = Decimal(str(item))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise HTTPException(422, f"{label} must be a valid number") from exc
        if not numeric.is_finite() or numeric < minimum or (maximum is not None and numeric > maximum):
            raise HTTPException(422, f"{label} is outside its allowed range")
        return numeric

    limits = {"age_min_at_application_years": (0, 120), "age_max_at_application_years": (0, 120),
              "age_max_at_maturity_years": (0, 120), "foir_max_pct": (0, 100),
              "ltv_max_pct": (0, 100), "bureau_min_score": (0, 900),
              "employer_min_months": (0, 1200), "employment_min_current_job_months": (0, 1200)}
    if key in limits:
        number(raw, key.replace("_", " "), *limits[key])
    elif key == "credit_approval_authority_matrix":
        from app.modules.los.services.credit_rules import CREDIT_APPROVAL_ROLE_ORDER
        bands = raw.get("bands") if isinstance(raw, dict) else raw
        if not isinstance(bands, list) or not bands or any(not isinstance(band, dict) for band in bands):
            raise HTTPException(422, "Enter approval authority bands")
        previous = Decimal(-1)
        previous_role = -1
        for index, band in enumerate(bands):
            role = band.get("role")
            if role not in CREDIT_APPROVAL_ROLE_ORDER:
                raise HTTPException(422, "Choose a configured Credit approval role, not an administrative role")
            role_index = CREDIT_APPROVAL_ROLE_ORDER.index(role)
            limit = band.get("max_amount")
            if role_index <= previous_role or (limit is None and index != len(bands) - 1):
                raise HTTPException(422, "Approval roles and amount limits must increase in order")
            bound = Decimal("Infinity") if limit is None else number(limit, "Approval amount limit")
            if bound <= previous:
                raise HTTPException(422, "Approval amount limits must increase")
            previous, previous_role = bound, role_index
    elif key == "credit_deviation_approval_matrix":
        from app.modules.los.services.credit_rules import CREDIT_APPROVAL_ROLE_ORDER
        rows = value.get("rules") if isinstance(value, dict) and set(value) == {"rules"} else value
        if not isinstance(rows, list) or not rows:
            raise HTTPException(422, "Enter at least one deviation rule")
        previous = {}
        wildcard = False
        for row in rows:
            if not isinstance(row, dict):
                raise HTTPException(422, "Each deviation rule must be an object")
            kind, role = row.get("deviation_type"), row.get("role")
            if not isinstance(kind, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}|\*", kind):
                raise HTTPException(422, "Enter a valid deviation type code")
            if wildcard and kind != "*":
                raise HTTPException(422, "Place general deviation rules after specific types")
            wildcard = wildcard or kind == "*"
            if role not in CREDIT_APPROVAL_ROLE_ORDER:
                raise HTTPException(422, "Choose a Credit approval role, not an administrative role")
            if "max_amount" not in row or "max_count" not in row:
                raise HTTPException(422, "Specify both amount and count limits (null means unlimited)")
            amount, count = row["max_amount"], row["max_count"]
            if count is not None and (type(count) is not int or count < 1):
                raise HTTPException(422, "Maximum deviation count must be a positive whole number")
            amount_bound = Decimal("Infinity") if amount is None else number(amount, "Maximum deviation amount", 1)
            count_bound = Decimal("Infinity") if count is None else Decimal(count)
            level = CREDIT_APPROVAL_ROLE_ORDER.index(role)
            if kind in previous:
                a, c, r = previous[kind]
                if amount_bound < a or count_bound < c or (amount_bound == a and count_bound == c) or level < r:
                    raise HTTPException(422, "Deviation limits and approval authority must increase in order")
            previous[kind] = (amount_bound, count_bound, level)
    elif key == "company_profile":
        required = {"legal_name", "registered_office", "city", "state", "postal_code"}
        allowed = required | {"cin", "gstin", "website", "customer_service_email", "customer_service_phone"}
        if not isinstance(value, dict) or not required <= value.keys() or not value.keys() <= allowed:
            raise HTTPException(422, "Enter legal name, registered office, city, state and postal code; only public company details are permitted")
        if any(not isinstance(v, str) or len(v) > 500 or not v.strip() for v in value.values()):
            raise HTTPException(422, "Company profile values must be non-empty text")
    elif key == "credit_rate_bands":
        bands = raw.get("bands") if isinstance(raw, dict) else raw
        if not isinstance(bands, list) or not bands or any(not isinstance(band, dict) for band in bands):
            raise HTTPException(422, "Enter credit rate bands")
        intervals = []
        for band in bands:
            rate = number(band.get("annual_rate_pct"), "Annual rate", 0, 1000)
            rate_min = number(band.get("rate_min_pa", rate), "Minimum annual rate", 0, 1000)
            rate_max = number(band.get("rate_max_pa", rate), "Maximum annual rate", 0, 1000)
            if not rate_min <= rate <= rate_max:
                raise HTTPException(422, "Annual rate must be within the configured rate range")
            bounds = []
            for field, upper in (("amount", None), ("score", 900)):
                low = number(band.get("min_" + field), field, 0, upper) if band.get("min_" + field) is not None else Decimal(0)
                high = number(band.get("max_" + field), field, 0, upper) if band.get("max_" + field) is not None else Decimal("Infinity")
                if high < low:
                    raise HTTPException(422, "Rate band maximum must not be below its minimum")
                bounds.extend((low, high))
            a0, a1, s0, s1 = bounds
            if any(a0 <= b1 and b0 <= a1 and s0 <= t1 and t0 <= s1 for b0, b1, t0, t1 in intervals):
                raise HTTPException(422, "Rate bands must not overlap")
            intervals.append(bounds)
    else:
        # Unknown policy semantics need an explicit validator before instant
        # activation. The legacy review route remains available for these.
        raise HTTPException(422, "Direct editing is not available for this policy type; use the existing policy review process")


def create_policy_router(database, table, actor_dependency, identify):
    router = APIRouter(prefix="/api/policies", tags=["Policy Master"])

    def require_role(user_id, allowed):
        roles = identify(user_id)
        codes = {row["code"] for row in roles}
        if not codes.intersection(allowed):
            raise HTTPException(403, "Policy Master access denied")
        return roles

    def policy_table():
        return table("los", "policy_master")

    def policy_dict(row):
        return {key: row[key] for key in row.keys()}

    def audit_policy(user_id, policy_id, action, row, old_value=None):
        publish_snapshot("policy", row)
        roles = ",".join(sorted({item["code"] for item in identify(user_id)})) or "UNKNOWN"
        publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user_id, actor_name=f"Employee {user_id}",
            actor_role=roles, occurred_at=datetime.now(timezone.utc).isoformat(), module="product_policy",
            entity="policy", entity_id=str(policy_id), action=action, old_value=jsonable_encoder(old_value), new_value=jsonable_encoder(row)))

    @router.get("")
    def list_policies(user: int = Depends(actor_dependency), product_code: str | None = None,
                      status: str | None = None):
        require_role(user, MAKER_ROLES | APPROVER_ROLES)
        policies = policy_table()
        query = select(policies).order_by(policies.c.product_code, policies.c.policy_key, policies.c.version.desc())
        if product_code:
            query = query.where(policies.c.product_code == product_code)
        if status:
            query = query.where(policies.c.status == status)
        with database("los").connect() as connection:
            rows = connection.execute(query).mappings().all()
        roles = {row["code"] for row in identify(user)}
        return {"items": [policy_dict(row) for row in rows],
                "can_edit": bool(roles & MAKER_ROLES),
                "can_approve": bool(roles & APPROVER_ROLES),
                "can_edit_current": bool(roles & MASTER_ADMINS)}

    @router.get("/{product_code}/{policy_key}/history")
    def policy_history(product_code: str, policy_key: str, user: int = Depends(actor_dependency)):
        require_role(user, MAKER_ROLES | APPROVER_ROLES)
        policies = policy_table()
        with database("los").connect() as connection:
            rows = connection.execute(select(policies).where(
                policies.c.product_code == product_code, policies.c.policy_key == policy_key
            ).order_by(policies.c.version.desc())).mappings().all()
        return {"items": [policy_dict(row) for row in rows]}

    @router.get("/effective/{product_code}")
    def get_effective_policies(product_code: str, as_of: date = Query(default_factory=date.today),
                               user: int = Depends(actor_dependency)):
        require_role(user, MAKER_ROLES | APPROVER_ROLES | {"SM", "BM", "PREOPS", "CREDIT", "PRESANCTION", "SANCTION", "POSTOPS", "DISBURSEMENT", "QC"})
        policies = policy_table()
        query = select(policies).where(
            policies.c.product_code.in_((product_code, "GLOBAL_DEFAULT")),
            policies.c.status == APPROVED,
            policies.c.effective_from <= as_of,
            (policies.c.effective_to.is_(None) | (policies.c.effective_to >= as_of)),
        ).order_by(case((policies.c.product_code == product_code, 0), else_=1),
                   policies.c.policy_key, policies.c.version.desc())
        with database("los").connect() as connection:
            rows = connection.execute(query).mappings().all()
        values = {}
        for row in rows:
            if row["policy_value"] is not None:
                values.setdefault(row["policy_key"], row["policy_value"])
        return {"product_code": product_code, "as_of": as_of, "policies": values}

    def save_current(data, user, policy_id=None):
        require_role(user, MASTER_ADMINS)
        policies = policy_table()
        stamp = datetime.now(timezone.utc).replace(tzinfo=None)
        day = date.today()
        with database("los").begin() as connection:
            source = None
            if policy_id is not None:
                source = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one_or_none()
                if source is None:
                    raise HTTPException(404, "Policy record not found")
            code = source["product_code"] if source else data.product_code
            key = source["policy_key"] if source else data.policy_key
            if key == "company_profile" and code != "GLOBAL_DEFAULT":
                raise HTTPException(422, "Save the company profile under Global default")
            validate_current_value(key, data.policy_value)
            rows = connection.execute(select(policies).where(policies.c.product_code == code,
                policies.c.policy_key == key).order_by(policies.c.version.desc()).with_for_update()).mappings().all()
            active = next((row for row in rows if row["status"] == APPROVED and row["effective_from"] <= day
                and (not row["effective_to"] or row["effective_to"] >= day)), None)
            current = active or (rows[0] if rows else None)
            if source is None and current is not None:
                raise HTTPException(409, "This policy already exists. Open it and save changes.")
            if source is not None and (current is None or current["id"] != policy_id):
                raise HTTPException(409, "This policy changed. Refresh and open the current record.")
            version = (rows[0]["version"] if rows else 0) + 1
            try:
                result = connection.execute(policies.insert().values(
                    product_code=code, policy_key=key, version=version, policy_value=data.policy_value,
                    description=data.description, status=APPROVED, effective_from=day, effective_to=None,
                    change_reason=data.change_reason, created_by=user, created_at=stamp,
                    approved_by=user, approved_at=stamp))
            except IntegrityError as exc:
                raise HTTPException(409, "This policy changed. Refresh and retry.") from exc
            row = policy_dict(connection.execute(select(policies).where(
                policies.c.id == result.inserted_primary_key[0])).mappings().one())
        audit_policy(user, row["id"], "SAVE_CURRENT", row, policy_dict(current) if current else None)
        return row

    @router.post("", status_code=201)
    def create_policy_draft(data: PolicyDraftInput, user: int = Depends(actor_dependency), direct: bool = False):
        if direct:
            return save_current(data, user)
        require_role(user, MAKER_ROLES)
        if data.effective_to and data.effective_to < data.effective_from:
            raise HTTPException(422, "Effective-to date must be on or after effective-from date")
        policies = policy_table()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            version = connection.scalar(select(func.max(policies.c.version)).where(
                policies.c.product_code == data.product_code, policies.c.policy_key == data.policy_key
            )) or 0
            result = connection.execute(policies.insert().values(
                product_code=data.product_code, policy_key=data.policy_key, version=version + 1,
                policy_value=data.policy_value, description=data.description, status=DRAFT,
                effective_from=data.effective_from, effective_to=data.effective_to,
                change_reason=data.change_reason, created_by=user, created_at=now,
            ))
            row = connection.execute(select(policies).where(policies.c.id == result.inserted_primary_key[0])).mappings().one()
        audit_policy(user, row["id"], "CREATE", policy_dict(row))
        return policy_dict(row)

    @router.post("/{policy_id}/draft", status_code=201)
    def start_policy_draft(policy_id: int, user: int = Depends(actor_dependency)):
        require_role(user, MAKER_ROLES)
        policies = policy_table()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            current = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one_or_none()
            if current is None:
                raise HTTPException(404, "Policy version not found")
            version = connection.scalar(select(func.max(policies.c.version)).where(
                policies.c.product_code == current["product_code"], policies.c.policy_key == current["policy_key"]
            )) or current["version"]
            result = connection.execute(policies.insert().values(
                product_code=current["product_code"], policy_key=current["policy_key"], version=version + 1,
                policy_value=current["policy_value"], description=current["description"], status=DRAFT,
                effective_from=current["effective_from"], effective_to=current["effective_to"],
                change_reason=f"Draft from version {current['version']}", created_by=user, created_at=now,
            ))
            row = connection.execute(select(policies).where(policies.c.id == result.inserted_primary_key[0])).mappings().one()
        audit_policy(user, row["id"], "CREATE_DRAFT", policy_dict(row))
        return policy_dict(row)

    @router.put("/{policy_id}", status_code=201)
    def update_policy_draft(policy_id: int, data: PolicyUpdateInput, user: int = Depends(actor_dependency), direct: bool = False):
        if direct:
            return save_current(data, user, policy_id)
        require_role(user, MAKER_ROLES)
        if data.effective_to and data.effective_to < data.effective_from:
            raise HTTPException(422, "Effective-to date must be on or after effective-from date")
        policies = policy_table()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            current = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one_or_none()
            if current is None:
                raise HTTPException(404, "Policy version not found")
            if current["status"] != DRAFT:
                raise HTTPException(409, "Only a pending policy draft can be edited")
            version = connection.scalar(select(func.max(policies.c.version)).where(
                policies.c.product_code == current["product_code"], policies.c.policy_key == current["policy_key"]
            ))
            connection.execute(policies.update().where(policies.c.id == policy_id).values(status=SUPERSEDED))
            result = connection.execute(policies.insert().values(
                product_code=current["product_code"], policy_key=current["policy_key"], version=version + 1,
                policy_value=data.policy_value, description=data.description, status=DRAFT,
                effective_from=data.effective_from, effective_to=data.effective_to,
                change_reason=data.change_reason, created_by=user, created_at=now,
            ))
            row = connection.execute(select(policies).where(policies.c.id == result.inserted_primary_key[0])).mappings().one()
        audit_policy(user, row["id"], "UPDATE_DRAFT", policy_dict(row))
        return policy_dict(row)

    @router.post("/{policy_id}/approve")
    def approve_policy(policy_id: int, data: PolicyDecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, APPROVER_ROLES)
        policies = policy_table()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            current = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one_or_none()
            if current is None:
                raise HTTPException(404, "Policy version not found")
            if current["status"] != DRAFT:
                raise HTTPException(409, "Only a pending policy draft can be approved")
            if current["created_by"] is not None and current["created_by"] == user:
                raise HTTPException(409, "Maker and approver must be different employees")
            effective_from = data.effective_from or current["effective_from"]
            effective_to = data.effective_to if data.effective_to is not None else current["effective_to"]
            if effective_to and effective_to < effective_from:
                raise HTTPException(422, "Effective-to date must be on or after effective-from date")
            approved = connection.execute(select(policies).where(
                policies.c.product_code == current["product_code"],
                policies.c.policy_key == current["policy_key"], policies.c.status == APPROVED,
            )).mappings().all()
            for active in approved:
                active_end = active["effective_to"] or date.max
                proposed_end = effective_to or date.max
                if effective_from <= active_end and active["effective_from"] <= proposed_end:
                    raise HTTPException(409, "Effective dates overlap an already approved policy version")
            connection.execute(policies.update().where(policies.c.id == policy_id).values(
                status=APPROVED, effective_from=effective_from, effective_to=effective_to,
                approved_by=user, approved_at=now,
            ))
            row = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one()
        audit_policy(user, policy_id, "APPROVE", policy_dict(row))
        return policy_dict(row)

    @router.post("/{policy_id}/reject")
    def reject_policy(policy_id: int, data: PolicyDecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, APPROVER_ROLES)
        policies = policy_table()
        with database("los").begin() as connection:
            current = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one_or_none()
            if current is None:
                raise HTTPException(404, "Policy version not found")
            if current["status"] != DRAFT:
                raise HTTPException(409, "Only a pending policy draft can be rejected")
            if current["created_by"] is not None and current["created_by"] == user:
                raise HTTPException(409, "Maker and approver must be different employees")
            connection.execute(policies.update().where(policies.c.id == policy_id).values(
                status=REJECTED, approved_by=user, approved_at=datetime.now(timezone.utc).replace(tzinfo=None),
                change_reason=(current["change_reason"] or "") + (" | Rejection: " + data.remarks if data.remarks else ""),
            ))
            row = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one()
        audit_policy(user, policy_id, "REJECT", policy_dict(row))
        return policy_dict(row)

    @router.delete("/{policy_id}")
    def deactivate_policy_version(policy_id: int, user: int = Depends(actor_dependency)):
        require_role(user, MAKER_ROLES)
        policies = policy_table()
        with database("los").begin() as connection:
            result = connection.execute(policies.update().where(
                policies.c.id == policy_id, policies.c.status != "INACTIVE"
            ).values(status="INACTIVE"))
            if result.rowcount != 1:
                raise HTTPException(404, "Policy version not found or already inactive")
            row = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one()
        audit_policy(user, policy_id, "DELETE", policy_dict(row))
        return policy_dict(row)

    return router
