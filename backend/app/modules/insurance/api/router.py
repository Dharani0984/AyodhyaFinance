"""Credit-life election, mapped form generation and MOCK insurer submission."""
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.shared.db import database, table
from app.modules.audit.public import make_event, publish_event
from app.modules.integration_adapter.public import submit_credit_life
from app.modules.insurance.services.field_mapping import map_membership_fields
from app.modules.documents.public import is_application_pack_signed


def create_router(actor_dependency, identify, context_loader):
    router = APIRouter(prefix="/api/insurance", tags=["Credit-life insurance"])

    def audit(user, app_id, action, request, details=None):
        publish_event(make_event(event_id=f"insurance-{secrets.token_hex(12)}", actor_id=user,
            actor_name=f"Employee {user}", actor_role="INSURANCE", occurred_at=datetime.now(timezone.utc).isoformat(),
            module="insurance", entity="application", entity_id=str(app_id), action=action,
            new_value=details or {}, ip_address=request.client.host if request.client else None,
            request_id=request.headers.get("x-request-id")))

    def roles(user): return {str(item.get("code", "")).upper() for item in identify(user)}
    def require_ops(user):
        if not roles(user).intersection({"OPS", "POSTOPS", "POST_OPS", "ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Operations access required")
    def require_admin(user):
        if not roles(user).intersection({"ADMIN", "SUPER_ADMIN"}): raise HTTPException(403, "Admin access required")

    class ElectionInput(BaseModel):
        plan_id: int = Field(gt=0)
        election: str = Field(pattern="^(OPT_IN|OPT_OUT)$")
        consent_mode: str = Field(pattern="^(CUSTOMER_ESIGN|CUSTOMER_OTP|CUSTOMER_SIGNED_COPY)$")
        nominee: dict = Field(default_factory=dict)
        sum_assured: Decimal | None = Field(default=None, gt=0)
        cover_term_months: int | None = Field(default=None, gt=0)

    class PlanInput(BaseModel):
        insurer_id: int = Field(gt=0)
        code: str = Field(min_length=2, max_length=48)
        name: str = Field(min_length=2, max_length=180)
        master_policy_number: str | None = Field(default=None, max_length=120)
        product_code: str = Field(default="*", max_length=64)
        eligibility_json: dict = Field(default_factory=dict)
        plan_options_json: list = Field(default_factory=list)
        section_38_json: dict = Field(default_factory=dict)

    class RateInput(BaseModel):
        age_min: int = Field(ge=18)
        age_max: int = Field(ge=18)
        term_min_months: int = Field(ge=1)
        term_max_months: int = Field(ge=1)
        sum_assured_min: Decimal = Field(gt=0)
        sum_assured_max: Decimal = Field(gt=0)
        rate_per_thousand: Decimal = Field(gt=0)
        gst_rate_pct: Decimal = Field(ge=0, le=100)
        effective_from: date
        effective_to: date | None = None

    class SubmissionInput(BaseModel):
        outcome: str = Field(default="submitted", pattern="^(submitted|accepted|rejected|certificate_issued|retry)$")

    class MappingInput(BaseModel):
        mapping_json: dict
        template_storage_key: str | None = None
        change_reason: str = Field(min_length=5, max_length=500)

    @router.get("/plans")
    def list_plans(user: int = Depends(actor_dependency)):
        target = table("insurance", "plans")
        with database("insurance").connect() as conn:
            rows = conn.execute(select(target).order_by(target.c.name)).mappings().all()
        return {"items": [dict(row) for row in rows]}

    @router.post("/plans", status_code=201)
    def create_plan(data: PlanInput, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        insurers = table("insurance", "insurers")
        plans = table("insurance", "plans")
        with database("insurance").connect() as conn:
            if not conn.execute(select(insurers.c.id).where(insurers.c.id == data.insurer_id, insurers.c.status == "ACTIVE")).first():
                raise HTTPException(422, "Choose an active insurer")
            version = (conn.execute(select(plans.c.version).where(plans.c.insurer_id == data.insurer_id, plans.c.code == data.code).order_by(plans.c.version.desc()).limit(1)).scalar_one_or_none() or 0) + 1
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("insurance").begin() as conn:
            result = conn.execute(plans.insert().values(**data.model_dump(), status="DRAFT", approval_status="DRAFT",
                version=version, maker_id=user, created_at=now))
            plan_id = result.inserted_primary_key[0]
        audit(user, 0, "INSURANCE_PLAN_DRAFTED", request, {"plan_id": plan_id, "version": version})
        return {"id": plan_id, "version": version, "status": "DRAFT"}

    @router.post("/plans/{plan_id}/approve")
    def approve_plan(plan_id: int, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        plans = table("insurance", "plans")
        with database("insurance").begin() as conn:
            plan = conn.execute(select(plans).where(plans.c.id == plan_id).with_for_update()).mappings().one_or_none()
            if not plan: raise HTTPException(404, "Plan not found")
            if plan["maker_id"] == user: raise HTTPException(409, "A different Admin must approve this plan")
            if not plan["master_policy_number"]: raise HTTPException(422, "Master policy number is required")
            conn.execute(plans.update().where(plans.c.id == plan_id).values(status="ACTIVE", approval_status="APPROVED", checker_id=user, approved_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        audit(user, 0, "INSURANCE_PLAN_APPROVED", request, {"plan_id": plan_id})
        return {"id": plan_id, "status": "ACTIVE", "approval_status": "APPROVED"}

    @router.post("/plans/{plan_id}/rates", status_code=201)
    def add_rate(plan_id: int, data: RateInput, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        if data.age_min > data.age_max or data.term_min_months > data.term_max_months or data.sum_assured_min > data.sum_assured_max:
            raise HTTPException(422, "Premium rate ranges are invalid")
        plans, rates = table("insurance", "plans"), table("insurance", "premium_rates")
        with database("insurance").connect() as conn:
            if not conn.execute(select(plans.c.id).where(plans.c.id == plan_id)).first(): raise HTTPException(404, "Plan not found")
            version = (conn.execute(select(rates.c.version).where(rates.c.plan_id == plan_id).order_by(rates.c.version.desc()).limit(1)).scalar_one_or_none() or 0) + 1
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("insurance").begin() as conn:
            result = conn.execute(rates.insert().values(plan_id=plan_id, **data.model_dump(), approval_status="DRAFT", version=version, maker_id=user, created_at=now))
            rate_id = result.inserted_primary_key[0]
        audit(user, 0, "INSURANCE_RATE_DRAFTED", request, {"rate_id": rate_id, "version": version})
        return {"id": rate_id, "version": version, "approval_status": "DRAFT"}

    @router.post("/rates/{rate_id}/approve")
    def approve_rate(rate_id: int, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        rates = table("insurance", "premium_rates")
        with database("insurance").begin() as conn:
            row = conn.execute(select(rates).where(rates.c.id == rate_id).with_for_update()).mappings().one_or_none()
            if not row: raise HTTPException(404, "Rate not found")
            if row["maker_id"] == user: raise HTTPException(409, "A different Admin must approve this rate")
            conn.execute(rates.update().where(rates.c.id == rate_id).values(approval_status="APPROVED", checker_id=user))
        audit(user, 0, "INSURANCE_RATE_APPROVED", request, {"rate_id": rate_id})
        return {"id": rate_id, "approval_status": "APPROVED"}

    @router.post("/plans/{plan_id}/form-mappings", status_code=201)
    def add_form_mapping(plan_id: int, data: MappingInput, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        plan = table("insurance", "plans")
        with database("insurance").connect() as conn:
            if not conn.execute(select(plan.c.id).where(plan.c.id == plan_id)).first(): raise HTTPException(404, "Plan not found")
        mapping = data.mapping_json
        if mapping.get("date_format") != "mm/dd/yyyy":
            raise HTTPException(422, "Kotak membership form DOB format must be mm/dd/yyyy")
        target = table("insurance", "form_mappings")
        with database("insurance").begin() as conn:
            version = (conn.execute(select(target.c.version).where(target.c.plan_id == plan_id).order_by(target.c.version.desc()).limit(1)).scalar_one_or_none() or 0) + 1
            inserted = conn.execute(target.insert().values(plan_id=plan_id, version=version,
                template_storage_key=data.template_storage_key, mapping_json=mapping, approval_status="DRAFT",
                maker_id=user, created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
            mapping_id = inserted.inserted_primary_key[0]
        audit(user, 0, "INSURANCE_FORM_MAPPING_DRAFTED", request, {"mapping_id": mapping_id, "version": version})
        return {"id": mapping_id, "version": version, "approval_status": "DRAFT"}

    @router.post("/form-mappings/{mapping_id}/approve")
    def approve_mapping(mapping_id: int, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        target = table("insurance", "form_mappings")
        with database("insurance").begin() as conn:
            row = conn.execute(select(target).where(target.c.id == mapping_id).with_for_update()).mappings().one_or_none()
            if not row: raise HTTPException(404, "Mapping not found")
            if row["maker_id"] == user: raise HTTPException(409, "A different Admin must approve this mapping")
            conn.execute(target.update().where(target.c.id == mapping_id).values(approval_status="APPROVED", checker_id=user, approved_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        audit(user, 0, "INSURANCE_FORM_MAPPING_APPROVED", request, {"mapping_id": mapping_id})
        return {"id": mapping_id, "approval_status": "APPROVED"}

    @router.post("/applications/{application_id}/election")
    def record_election(application_id: int, data: ElectionInput, request: Request, user: int = Depends(actor_dependency)):
        from app.modules.los.public import downstream_nominee
        require_ops(user); context = context_loader(application_id, user)
        application_nominee = context.get("application_nominee") or {}
        nominee_payload = downstream_nominee(application_nominee, data.nominee)
        plan_table, rates = table("insurance", "plans"), table("insurance", "premium_rates")
        with database("insurance").connect() as conn:
            plan = conn.execute(select(plan_table).where(plan_table.c.id == data.plan_id,
                plan_table.c.product_code.in_([context.get("product_code", ""), "*"]),
                plan_table.c.approval_status == "APPROVED", plan_table.c.status == "ACTIVE")).mappings().one_or_none()
            rate = None
            if data.election == "OPT_IN" and data.sum_assured and data.cover_term_months:
                age = context.get("borrower_age")
                if age is None: raise HTTPException(422, "Verified borrower date of birth is required for eligibility")
                candidate = conn.execute(select(rates).where(rates.c.plan_id == data.plan_id,
                    rates.c.approval_status == "APPROVED", rates.c.age_min <= age, rates.c.age_max >= age,
                    rates.c.term_min_months <= data.cover_term_months, rates.c.term_max_months >= data.cover_term_months,
                    rates.c.sum_assured_min <= data.sum_assured, rates.c.sum_assured_max >= data.sum_assured)).mappings().first()
                rate = dict(candidate) if candidate else None
        if not plan: raise HTTPException(409, "No approved active insurance plan is configured for this product")
        if data.election == "OPT_IN":
            if not nominee_payload.get("name") or not nominee_payload.get("relationship"):
                raise HTTPException(422, "Nominee name and relationship are required for opt-in")
            if data.cover_term_months != context.get("approved_credit", {}).get("tenure_months"):
                raise HTTPException(422, "Insurance cover term must equal the approved loan tenure")
            if not rate: raise HTTPException(422, "No approved age, term and sum-assured premium rate matches this election")
            base = (data.sum_assured * Decimal(str(rate["rate_per_thousand"])) / Decimal("1000")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            gst = (base * Decimal(str(rate["gst_rate_pct"])) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else: base = gst = Decimal("0")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        target = table("insurance", "elections")
        with database("insurance").begin() as conn:
            inserted = conn.execute(target.insert().values(application_id=application_id, plan_id=data.plan_id,
                election=data.election, consent_mode="PENDING_CUSTOMER_ESIGN", consent_recorded_by=None, consent_recorded_at=now,
                consent_reference=None, nominee_json=nominee_payload if data.election == "OPT_IN" else {},
                sum_assured=data.sum_assured if data.election == "OPT_IN" else None,
                cover_term_months=data.cover_term_months if data.election == "OPT_IN" else None,
                premium_base=base, premium_gst=gst, premium_total=base + gst, status="PENDING_CUSTOMER_ESIGN",
                health_status="PENDING" if data.election == "OPT_IN" else "NOT_APPLICABLE", created_at=now, updated_at=now))
            election_id = inserted.inserted_primary_key[0]
        audit(user, application_id, "INSURANCE_" + data.election, request, {"election_id": election_id, "premium_total": str(base + gst)})
        return {"id": election_id, "election": data.election, "status": "PENDING_CUSTOMER_ESIGN",
            "premium_base": str(base), "premium_gst": str(gst), "premium_total": str(base + gst),
            "health_status": "PENDING" if data.election == "OPT_IN" else "NOT_APPLICABLE"}

    @router.post("/applications/{application_id}/submissions/{election_id}")
    def submit_form(application_id: int, election_id: int, data: SubmissionInput, request: Request, user: int = Depends(actor_dependency)):
        require_ops(user); context = context_loader(application_id, user)
        election_table = table("insurance", "elections")
        with database("insurance").connect() as conn:
            election = conn.execute(select(election_table).where(election_table.c.id == election_id,
                election_table.c.application_id == application_id)).mappings().one_or_none()
        if not election: raise HTTPException(404, "Election not found")
        from app.modules.los.public import current_revision_time
        corrected_at = current_revision_time(application_id)
        if corrected_at and election["created_at"] < corrected_at:
            raise HTTPException(409, "Insurance election is outdated. Record the customer election and consent again.")
        if election["election"] != "OPT_IN": raise HTTPException(409, "Opt-out creates no insurance submission or document")
        if election["health_status"] != "CLEARED": raise HTTPException(409, "Customer health declaration must be completed and referred answers cleared in e-sign")
        if not is_application_pack_signed(application_id): raise HTTPException(409, "Completed e-sign is required before insurer submission")
        form = _mapped_form(context, dict(election))
        key = sha256(f"{application_id}:{election_id}:{json.dumps(form,sort_keys=True,default=str)}".encode()).hexdigest()
        result = submit_credit_life({"idempotency_key": key, "membership_form": form,
            "premium_total": str(election["premium_total"]), "issued_at": datetime.now(timezone.utc).isoformat()}, outcome=data.outcome)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        target = table("insurance", "submissions")
        with database("insurance").begin() as conn:
            conn.execute(target.insert().values(election_id=election_id, status=result["status"], provider_reference=result["reference"],
                request_json={"field_names": sorted(form.keys()), "field_values_sha256": sha256(json.dumps(form, sort_keys=True, default=str).encode()).hexdigest()},
                response_json={"status": result["status"], "reference": result["reference"]}, attempt_count=1,
                submitted_at=now if result["status"] != "RETRY" else None, updated_at=now, created_by=user))
            if result.get("remittance") is not None:
                conn.execute(table("insurance", "remittances").insert().values(election_id=election_id,
                    application_id=application_id, amount=Decimal(str(result["remittance"])), status="PUBLISHED",
                    idempotency_key=f"{application_id}:{election_id}:premium", published_at=now, created_at=now))
            if result.get("certificate"):
                cert = result["certificate"]
                conn.execute(table("insurance", "certificates").insert().values(election_id=election_id,
                    certificate_number=cert["certificate_number"], storage_key="MOCK_CERTIFICATE", sha256=sha256(json.dumps(cert).encode()).hexdigest(),
                    issued_at=now, received_at=now))
        audit(user, application_id, "INSURER_" + result["status"], request, {"election_id": election_id, "reference": result["reference"]})
        return {"status": result["status"], "reference": result["reference"], "membership_form": form,
            "certificate": result.get("certificate"), "remittance": result.get("remittance")}

    @router.get("/applications/{application_id}/status")
    def status(application_id: int, user: int = Depends(actor_dependency)):
        context_loader(application_id, user)
        elections, submissions = table("insurance", "elections"), table("insurance", "submissions")
        with database("insurance").connect() as conn:
            items = conn.execute(select(elections).where(elections.c.application_id == application_id).order_by(elections.c.id.desc())).mappings().all()
            result=[]
            for item in items:
                latest = conn.execute(select(submissions).where(submissions.c.election_id == item["id"]).order_by(submissions.c.id.desc()).limit(1)).mappings().one_or_none()
                result.append({"election": dict(item), "submission": dict(latest) if latest else None})
        return {"items": result}

    return router


def _mapped_form(context, election):
    """Return only fields from the approved mapping. Never insert scribe text by default."""
    from app.modules.los.public import downstream_nominee
    mapping_table = table("insurance", "form_mappings")
    with database("insurance").connect() as conn:
        mapping = conn.execute(select(mapping_table).where(mapping_table.c.plan_id == election["plan_id"],
            mapping_table.c.approval_status == "APPROVED").order_by(mapping_table.c.version.desc()).limit(1)).mappings().one_or_none()
    if not mapping: raise HTTPException(409, "Admin-approved insurer form mapping is required")
    values = dict(context.get("template_values") or {})
    plan_table = table("insurance", "plans")
    with database("insurance").connect() as conn:
        plan = conn.execute(select(plan_table).where(plan_table.c.id == election["plan_id"])).mappings().one()
    nominee_payload = downstream_nominee(context.get("application_nominee"), election["nominee_json"])
    values["insurance"] = {"master_policy_number": plan["master_policy_number"],
        "plan_option": plan["plan_options_json"], "sum_assured": election["sum_assured"],
        "premium_total": election["premium_total"], "cover_term_months": election["cover_term_months"],
        "nominee": nominee_payload, "section_38_assignment": plan["section_38_json"]}
    fields = dict(mapping["mapping_json"].get("fields") or {})
    try:
        form = map_membership_fields(values, fields, mapping["mapping_json"].get("optional_fields", []))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    form.update({"nominee": nominee_payload, "sum_assured": str(election["sum_assured"]),
        "premium": str(election["premium_total"]), "cover_term": election["cover_term_months"]})
    return form
