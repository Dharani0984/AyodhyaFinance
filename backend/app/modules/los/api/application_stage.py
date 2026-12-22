"""Application-stage routes for Personal and Employee loan origination."""
from datetime import date, datetime, timezone
from decimal import Decimal
import csv
import hashlib
import io
import logging
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, text
from sqlalchemy.exc import IntegrityError

from app.modules.identity_org.public import (
    accessible_branches, branch_snapshot, branch_sourcing_employees,
    employee_snapshot, employee_brief, has_role, identify,
)
from app.modules.product_policy.public import (
    ProductUnavailable,
    calculate_fee_breakup, get_application_product,
    list_application_products,
)
from app.modules.masters.public import get_reason_code, list_reason_codes, get_city_by_pincode, add_working_hours
from app.modules.audit.public import make_event, publish_event
from app.shared.db import database, table
from app.shared.rule_registry import application_document_requirements, evaluate_application_rules, psr_photos_complete
from app.shared.events.bus import event_bus
from app.shared.events.contracts import NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION, NotificationRequestedV1
from app.modules.los.schemas.application_stage import LeadInput
from app.modules.los.services.application_clock import application_clocks
from app.modules.los.services.application_rules import active_product_pan_matches, age_in_years, matches_step_owner, product_limit_failures, valid_mobile
from app.modules.los.services.rule_registry import missing_required_fields, section_validation_rule
from app.modules.los.services.customer_onboarding import clean_draft, validate_profile, borrower_projection
from app.modules.los.services.document_parties import validate_document_party, is_case_checklist_evidence, validate_master_party, append_master_party_readiness, borrower_requirement
from app.modules.los.services.nominee import application_parties, sync_nominee_from_party, validate_nominee

logger = logging.getLogger("ayodhya.application_stage")



def create_application_stage_router(actor_dependency):
    router = APIRouter(prefix="/api/los/application", tags=["Application Stage"])
    stages = table("los", "application_stage_cases")
    sections = table("los", "application_stage_sections")
    docs = table("los", "application_stage_documents")
    history = table("los", "application_stage_history")
    psr_photos = table("los", "application_stage_psr_photos")

    def now():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def application_readiness_config(product):
        configuration = dict(product.get("configuration") or {})
        required_documents = list(configuration.get("required_documents") or [])
        app = dict(configuration.get("application_stage") or {})
        mandatory = list(app.get("mandatory_sections") or [])
        for tab in app.get("tabs", []):
            if isinstance(tab, dict) and tab.get("required") and tab.get("required_at_stage", "Application") == "Application":
                for section in tab.get("section_codes", []):
                    if section not in mandatory:
                        mandatory.append(section)
        if mandatory:
            configuration["application_stage"] = {**app, "mandatory_sections": mandatory}
        for item in product.get("document_configuration", product.get("document_checklist")) or []:
            if borrower_requirement(item) and (item.get("upload_available", True) or
                    item.get("configuration_reason") == "Upload formats or size limit not configured"):
                code = item.get("document_code") or item.get("code")
                if code and code.lower() not in {doc.lower() for doc in required_documents}:
                    required_documents.append(code)
        configuration["required_documents"] = required_documents
        return configuration

    def application_workflow(product_code):
        master = table("los", "workflow_master")
        with database("los").connect() as connection:
            row = connection.execute(select(master.c.configuration).where(master.c.id == 1)).scalar_one_or_none()
        if not row:
            raise HTTPException(503, "Application workflow configuration is unavailable")
        product_config = (row.get("products") or {}).get(product_code)
        if not product_config:
            raise HTTPException(422, "Product has no approved Application workflow configuration")
        stages_config = product_config.get("stages") or row.get("stages") or []
        if not isinstance(stages_config, list):
            raise HTTPException(503, "Application workflow stages are invalid")

        # Workflow master data can be edited independently of this endpoint. Ignore
        # malformed rows here so an incomplete step cannot turn lead registration
        # into an unhandled KeyError. Keep the saved master untouched for correction.
        normalized_stages = []
        for stage_config in stages_config:
            if not isinstance(stage_config, dict):
                continue
            stage = dict(stage_config)
            raw_steps = stage.get("steps")
            stage["steps"] = [
                {**item, "label": item["label"].strip()}
                for item in (raw_steps if isinstance(raw_steps, list) else [])
                if isinstance(item, dict)
                and isinstance(item.get("label"), str)
                and item["label"].strip()
            ]
            normalized_stages.append(stage)

        by_label = {item.get("label"): item for item in normalized_stages
                    if isinstance(item.get("label"), str) and item.get("label").strip()}
        application_stage = by_label.get("Application")
        pre_ops_stage = by_label.get("Pre-Ops")
        if not application_stage or not pre_ops_stage:
            raise HTTPException(503, "Application and Pre-Ops workflow steps are not configured")
        return application_stage, pre_ops_stage, {**product_config, "stages": normalized_stages}


    def workflow_step(product_code, step_code):
        app_stage, pre_ops_stage, _ = application_workflow(product_code)
        for stage_config in (app_stage, pre_ops_stage):
            for item in stage_config.get("steps") or []:
                if item.get("code") == step_code:
                    return item
        return None

    def actor_role(user_id, branch_id):
        roles = {row["code"] for row in identify(user_id, branch_id)}
        if has_role(user_id, {"SUPER_ADMIN"}):
            roles.add("SUPER_ADMIN")
        return roles

    def ensure_branch(user_id, branch_id, write=False):
        branch = branch_snapshot(user_id, branch_id)
        if not branch:
            raise HTTPException(404, "Branch is unavailable")
        roles = actor_role(user_id, branch_id)
        if write and not roles.intersection({"SM", "BM", "ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Only SM, BM or Admin can edit the Application stage")
        return branch

    def visible_case_scope(user_id, permitted, requested_branch=None):
        if not permitted:
            raise HTTPException(403, "No branch access is configured for this employee")
        if requested_branch and requested_branch not in permitted:
            raise HTTPException(403, "Branch access denied")
        branches_to_check = [requested_branch] if requested_branch else sorted(permitted)
        workflow_table = table("los", "workflow_master")
        with database("los").connect() as connection:
            config = connection.execute(select(workflow_table.c.configuration).where(
                workflow_table.c.id == 1)).scalar_one_or_none() or {}
        branch_wide_sm = bool((config.get("application_stage_access") or {}).get("sm_branch_wide_access", False))
        scopes = []
        for branch_id in branches_to_check:
            roles = actor_role(user_id, branch_id)
            if roles.intersection({"ADMIN", "SUPER_ADMIN", "BM"}):
                scopes.append(stages.c.branch_id == branch_id)
            elif "SM" in roles:
                scopes.append(stages.c.branch_id == branch_id if branch_wide_sm else
                              (stages.c.branch_id == branch_id) & (stages.c.sourcing_employee_id == user_id))
        if not scopes:
            raise HTTPException(403, "No Application-stage access is configured for this employee")
        return or_(*scopes)

    def get_case(case_id, user_id, write=False):
        with database("los").connect() as connection:
            row = connection.execute(select(stages).where(stages.c.id == case_id,
                stages.c.deleted_at.is_(None))).mappings().one_or_none()
        if row is None:
            raise HTTPException(404, "Lead or application not found")
        ensure_branch(user_id, row["branch_id"], write)
        roles = actor_role(user_id, row["branch_id"])
        if write:
            configured_step = workflow_step(row["product_code"], row["step"])
            owner = configured_step.get("owner_role") if configured_step else None
            if owner and not (roles.intersection({"ADMIN", "SUPER_ADMIN"}) or matches_step_owner(owner, roles)):
                raise HTTPException(403, "Only the configured step owner or Admin can act on this step")
        if write and "SM" in roles and not roles.intersection({"BM", "ADMIN", "SUPER_ADMIN"}) and row["sourcing_employee_id"] != user_id:
            raise HTTPException(403, "SM can edit only cases sourced by them")
        return dict(row)

    def publish_change(user_id, entity, entity_id, action, branch_id, old_value=None,
                       new_value=None, reason=None, request=None):
        values = dict(event_id=str(uuid.uuid4()), actor_id=user_id, actor_name=f"Employee {user_id}",
            actor_role=",".join(sorted(actor_role(user_id, branch_id))) or "UNKNOWN",
            branch_id=branch_id, occurred_at=now().isoformat(), module="los",
            entity=entity, entity_id=str(entity_id), action=action,
            old_value=old_value, new_value=new_value, reason=reason)
        if request is not None:
            values["ip_address"] = request.client.host if request.client else None
            values["request_id"] = request.headers.get("X-Request-ID")
        publish_event(make_event(**values))

    def history_entry(connection, case_id, user_id, action, old_step, new_step,
                      old_status, new_status, details=None, reason=None):
        connection.execute(history.insert().values(
            case_id=case_id, actor_id=user_id, action=action, from_step=old_step,
            to_step=new_step, from_status=old_status, to_status=new_status,
            reason=reason, details=details or {}, created_at=now(),
        ))

    def ensure_customer(row):
        """Create or reuse the canonical customer record used by legacy LOS screens."""
        customers = table("customer", "customers")
        stamp = now()
        with database("customer").begin() as connection:
            existing = connection.execute(select(customers).where(
                customers.c.mobile == row["mobile"]
            )).mappings().one_or_none()
            if existing:
                return existing["id"]
            result = connection.execute(customers.insert().values(
                customer_code="CUS-" + uuid.uuid4().hex[:12].upper(),
                full_name=row["customer_name"], mobile=row["mobile"],
                email=(row["email"].strip().lower() if row["email"] else None),
                customer_type="INDIVIDUAL", created_at=stamp,
            ))
            return result.inserted_primary_key[0]

    def submit_customer_profile(row, profile):
        """Idempotent customer creation, never identify a person by mobile alone."""
        customers = table("customer", "customers")
        try:
            with database("customer").begin() as connection:
                matches = connection.execute(select(customers).where(or_(
                    customers.c.onboarding_lead_number == row["lead_number"],
                    customers.c.onboarding_pan == profile["pan"],
                    customers.c.mobile == profile["mobile"],
                )).with_for_update()).mappings().all()
                if matches:
                    if len(matches) == 1:
                        existing = matches[0]
                        saved = existing["onboarding_profile"] or {}
                        if (existing["onboarding_pan"] == profile["pan"]
                                and existing["mobile"] == profile["mobile"]
                                and saved.get("date_of_birth") == profile["date_of_birth"]
                                and existing["full_name"].casefold() == profile["full_name"].casefold()):
                            return existing["id"], existing["customer_code"]
                    raise HTTPException(409, "A customer already matches this PAN or mobile. Ask the authorised team to resolve the identity before creating another customer.")
                code = "CUS-" + uuid.uuid4().hex[:12].upper()
                result = connection.execute(customers.insert().values(
                    customer_code=code, full_name=profile["full_name"], mobile=profile["mobile"],
                    email=profile["email"], customer_type="INDIVIDUAL", created_at=now(),
                    onboarding_profile=profile, onboarding_pan=profile["pan"],
                    onboarding_lead_number=row["lead_number"],
                ))
                return result.inserted_primary_key[0], code
        except IntegrityError as exc:
            raise HTTPException(409, "Customer identity was created concurrently. Reload and retry.") from exc

    def linked_customer(row, connection=None, include_profile=False):
        if not row.get("legacy_application_id"):
            return {}
        canonical = table("los", "application_details")
        if connection is None:
            with database("los").connect() as db:
                customer_id = db.scalar(select(canonical.c.customer_id).where(canonical.c.id == row["legacy_application_id"]))
        else:
            customer_id = connection.scalar(select(canonical.c.customer_id).where(canonical.c.id == row["legacy_application_id"]))
        customers = table("customer", "customers")
        with database("customer").connect() as db:
            columns = [customers.c.customer_code]
            if include_profile:
                columns.append(customers.c.onboarding_profile)
            record = db.execute(select(*columns).where(customers.c.id == customer_id)).mappings().one_or_none() or {}
        return {"customer_id": customer_id, "customer_code": record.get("customer_code"),
                **({"customer_profile": record.get("onboarding_profile")} if include_profile else {})}

    @router.put("/leads/{case_id}/customer-profile")
    def save_customer_profile(case_id: int, data: dict, user: int = Depends(actor_dependency)):
        get_case(case_id, user, write=True)
        draft = clean_draft(data)
        with database("los").begin() as connection:
            row = lock_case(connection, case_id)
            if row["application_number"] or row.get("legacy_application_id"):
                raise HTTPException(409, "Customer onboarding is already submitted")
            payload = {**(row.get("payload") or {}), "customer_onboarding_draft": draft}
            connection.execute(stages.update().where(stages.c.id == case_id).values(payload=payload, updated_at=now()))
        return {"status": "DRAFT", "profile": draft}

    def ensure_canonical_case(connection, row, application_number, user_id, customer_id, stamp):
        """Create the standard LOS records without cross-module SQL or joins."""
        if row.get("legacy_application_id"):
            connection.execute(stages.update().where(stages.c.id == row["id"]).values(
                application_number=application_number, updated_at=stamp
            ))
            return row["legacy_application_id"]
        canonical_cases = table("los", "application_details")
        canonical_requirements = table("los", "loan_requirement")
        canonical_summary = table("los", "los_summary")
        canonical_history = table("los", "stage_history")
        existing = connection.execute(select(canonical_cases.c.id).where(
            canonical_cases.c.application_number == application_number
        )).scalar_one_or_none()
        if existing:
            connection.execute(stages.update().where(stages.c.id == row["id"]).values(
                legacy_application_id=existing, application_number=application_number, updated_at=stamp
            ))
            return existing

        assignments = identify(user_id, row["branch_id"])
        actor_assignment = next((item for role_code in ("BM", "SM", "ADMIN", "SUPER_ADMIN")
                                 for item in assignments if item["code"] == role_code), None)
        if actor_assignment is None:
            raise HTTPException(403, "An active branch role is required to create the LOS case")
        product = get_application_product(row["product_code"], row["sub_product_code"])
        product_version_id = product.get("legacy_product_version_id") or product["id"]
        inserted = connection.execute(canonical_cases.insert().values(
            application_number=application_number,
            customer_id=customer_id,
            user_id=user_id,
            sourced_by_user_id=row["sourcing_employee_id"],
            branch_id=row["branch_id"],
            role_id=actor_assignment["role_id"],
            created_at=stamp,
        ))
        application_id = inserted.inserted_primary_key[0]
        connection.execute(canonical_requirements.insert().values(
            application_id=application_id,
            product_version_id=product_version_id,
            requested_amount=row["requested_amount"],
            tenure_months=row["tenure_months"],
            purpose=row["loan_purpose"],
            product_fields={},
        ))
        initial_stage = row.get("stage") or "Application"
        initial_step = row.get("step") or "Application Entry"
        initial_status = "Submitted" if row.get("sales_locked") else "Draft"
        connection.execute(canonical_summary.insert().values(
            application_id=application_id, stage=initial_stage, sub_stage=initial_step,
            status=initial_status, assignee_user_id=None if row.get("sales_locked") else user_id,
            stage_entered_at=stamp,
        ))
        connection.execute(canonical_history.insert().values(
            application_id=application_id, actor_id=user_id, from_stage="Application",
            to_stage=initial_stage,
            remarks=("Application case linked from Application-stage intake"
                     if initial_stage == "Application" else "Previously submitted application linked to canonical LOS"),
            elapsed_seconds=0, created_at=stamp,
        ))
        connection.execute(stages.update().where(stages.c.id == row["id"]).values(
            legacy_application_id=application_id, application_number=application_number, updated_at=stamp
        ))
        return application_id

    @router.get("/options")
    def options(branch_id: int | None = None, user: int = Depends(actor_dependency)):
        branches = accessible_branches(user)
        employees = branch_sourcing_employees(user, branch_id) if branch_id else []
        master = table("los", "workflow_master")
        with database("los").connect() as connection:
            workflow = connection.execute(select(master.c.configuration).where(master.c.id == 1)).scalar_one_or_none() or {}
        configured = (workflow.get("products") or {})
        products = []
        for item in list_application_products():
            flow = configured.get(item["product_code"])
            if not flow or not any(stage.get("label") == "Application" for stage in flow.get("stages") or []):
                continue
            item = dict(item)
            item["configuration"] = {**(item.get("configuration") or {}),
                "application_stage": flow.get("application_stage") or {}}
            products.append(item)
        return {"branches": branches, "employees": employees, "products": products,
            "duplicate_override_reasons": list_reason_codes("DUPLICATE_OVERRIDE", "Application")}

    @router.get("/case-header")
    def case_header(branch_id: int, application_number: str, user: int = Depends(actor_dependency)):
        ensure_branch(user, branch_id)
        canonical_cases = table("los", "application_details")
        with database("los").connect() as connection:
            canonical_id = connection.execute(select(canonical_cases.c.id).where(
                canonical_cases.c.application_number == application_number
            )).scalar_one_or_none()
            case_link = stages.c.application_number == application_number
            if canonical_id is not None:
                case_link = or_(case_link, stages.c.legacy_application_id == canonical_id)
            row = connection.execute(select(stages).where(
                stages.c.branch_id == branch_id, case_link, stages.c.deleted_at.is_(None)
            ).order_by(stages.c.updated_at.desc(), stages.c.id.desc()).limit(1)).mappings().first()
        if row is None:
            # Older and development-seeded cases can predate the application
            # stage link while still carrying the sourcing assignment on the
            # canonical application. Return that stable snapshot instead of
            # making the case header display a blank SM / BM.
            if canonical_id is None:
                raise HTTPException(404, "Application-stage case link not found")
            cases = table("los", "application_details")
            with database("los").connect() as connection:
                canonical = connection.execute(select(cases.c.id, cases.c.branch_id,
                    cases.c.user_id, cases.c.sourced_by_user_id, cases.c.created_at).where(
                    cases.c.id == canonical_id)).mappings().one_or_none()
            if not canonical:
                raise HTTPException(404, "Application-stage case link not found")
            if int(canonical["branch_id"]) != int(branch_id):
                raise HTTPException(404, "Application-stage case link not found")
            source_person = employee_snapshot(user, branch_id, int(canonical["sourced_by_user_id"])) if canonical["sourced_by_user_id"] else None
            creator = employee_brief(user, branch_id, int(canonical["user_id"])) if canonical["user_id"] else None
            return {
                "application_stage_case_id": None,
                "source": None,
                "source_name_code": None,
                "created_by": canonical["user_id"],
                "created_by_name": creator.get("full_name") if creator else None,
                "created_at": canonical["created_at"],
                "sourcing_employee_id": canonical["sourced_by_user_id"],
                "sourcing_employee_name_snapshot": (source_person or {}).get("full_name"),
                "sourcing_employee_code_snapshot": (source_person or {}).get("employee_code"),
                "sourcing_employee_role_snapshot": (source_person or {}).get("role_code"),
            }
        creator = employee_brief(user, branch_id, row["created_by"]) if row.get("created_by") else None
        values = dict(row)
        return {
            "application_stage_case_id": values["id"],
            "source": values.get("source"),
            "source_name_code": values.get("source_name_code"),
            "created_by": values.get("created_by"),
            "created_by_name": creator.get("full_name") if creator else None,
            "created_at": values.get("created_at"),
            "sourcing_employee_id": values.get("sourcing_employee_id"),
            "sourcing_employee_name_snapshot": values.get("sourcing_employee_name_snapshot"),
            "sourcing_employee_code_snapshot": values.get("sourcing_employee_code_snapshot"),
            "sourcing_employee_role_snapshot": values.get("sourcing_employee_role_snapshot"),
        }

    @router.get("/branches/{branch_id}/sourcing-employees")
    def source_employees(branch_id: int, user: int = Depends(actor_dependency)):
        return {"branch_id": branch_id, "items": branch_sourcing_employees(user, branch_id)}

    @router.get("/pincodes/{pincode}")
    def pincode(pincode: str, user: int = Depends(actor_dependency)):
        if not re.fullmatch(r"[0-9]{6}", pincode):
            raise HTTPException(422, "Enter a valid 6-digit pincode")
        result = get_city_by_pincode(pincode)
        if result is None:
            raise HTTPException(404, "Pincode not found")
        return result

    @router.post("/leads", status_code=201)
    def create_lead(data: LeadInput, request: Request, user: int = Depends(actor_dependency)):
        branch = ensure_branch(user, data.branch_id, write=True)
        employee = employee_snapshot(user, data.branch_id, data.sourcing_employee_id)
        if employee is None:
            raise HTTPException(422, {"message": "Choose an active SM or BM assigned to this branch", "field": "sourcing_employee_id"})
        if data.email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", data.email):
            raise HTTPException(422, {"message": "Enter a valid email address", "field": "email"})
        product = get_application_product(data.product_code, data.sub_product_code)
        _, _, configured_product = application_workflow(data.product_code)
        product_rules = configured_product.get("application_stage") or {}
        source_options = product_rules.get("sources") or []
        if not source_options:
            raise HTTPException(409, "Lead source options are not configured for the approved product")
        if data.source not in source_options:
            raise HTTPException(422, {"message": "Choose a lead source configured for the approved product", "field": "source"})
        if data.date_of_birth >= date.today():
            raise HTTPException(422, {"message": "Date of birth must be earlier than today", "field": "date_of_birth"})
        failures = product_limit_failures(product, data.requested_amount, data.tenure_months)
        policy_values = product.get("policies", {})
        today = date.today()
        age = age_in_years(data.date_of_birth, today)
        def policy_number(key):
            value = policy_values.get(key, {})
            return value.get("value") if isinstance(value, dict) else value
        age_min = policy_number("age_min_at_application_years")
        age_max = policy_number("age_max_at_application_years")
        maturity_max = policy_number("age_max_at_maturity_years")
        if age_min is None or age_max is None or maturity_max is None:
            raise HTTPException(409, "Approved minimum and maximum age policies are required before lead registration")
        if age_min is not None and age < int(age_min):
            failures.append({"rule_code": "AGE_MIN", "actual": age, "threshold": age_min})
        if age_max is not None and age > int(age_max):
            failures.append({"rule_code": "AGE_MAX_AT_APPLICATION", "actual": age, "threshold": age_max})
        month_index = today.year * 12 + today.month - 1 + data.tenure_months
        maturity_year, maturity_month = month_index // 12, month_index % 12 + 1
        import calendar
        maturity_date = date(maturity_year, maturity_month, min(today.day, calendar.monthrange(maturity_year, maturity_month)[1]))
        maturity_age = maturity_date.year - data.date_of_birth.year - ((maturity_date.month, maturity_date.day) < (data.date_of_birth.month, data.date_of_birth.day))
        if maturity_age > int(maturity_max):
            failures.append({"rule_code": "AGE_MAX_AT_MATURITY", "actual": maturity_age, "threshold": maturity_max})
        if failures:
            raise HTTPException(422, {"message": "Lead does not meet approved product limits or age policy",
                                      "failed_rules": failures})
        matches = []
        with database("los").connect() as connection:
            query = select(stages.c.id, stages.c.application_number, stages.c.lead_number,
                stages.c.customer_name, stages.c.product_code, stages.c.status, stages.c.stage,
                stages.c.mobile, stages.c.pan).where(stages.c.deleted_at.is_(None))
            query = query.where((stages.c.mobile == data.mobile) |
                (stages.c.pan == data.pan if data.pan else stages.c.id == -1))
            matches = [dict(row) for row in connection.execute(query.order_by(stages.c.created_at.desc()).limit(30)).mappings()]
        active_same = active_product_pan_matches(matches, data.product_code, data.pan)
        override = bool(matches)
        if active_same and not has_role(user, {"ADMIN", "SUPER_ADMIN"}, data.branch_id):
            raise HTTPException(409, {"message": "An active application already exists for this PAN and product",
                                      "matches": matches, "admin_override_required": True})
        if matches:
            if not data.duplicate_override_reason_code:
                raise HTTPException(409, {"message": "Possible duplicate applications found. Select a reason to proceed.",
                                          "matches": matches})
            reason = get_reason_code(data.duplicate_override_reason_code, "DUPLICATE_OVERRIDE", "Application")
            if reason is None:
                raise HTTPException(422, {"message": "Select an active duplicate override reason code", "field": "duplicate_override_reason_code"})
            if active_same and not has_role(user, {"ADMIN", "SUPER_ADMIN"}, data.branch_id):
                raise HTTPException(403, "Only Admin can override an active same-product PAN match")
        code = uuid.uuid4().hex[:10].upper()
        payload = {"product_version_id": product["id"], "application_stage": "Application"}
        application_stage, _, _ = application_workflow(data.product_code)
        configured_steps = application_stage.get("steps") or []
        if not configured_steps:
            raise HTTPException(422, "Application steps are not configured for this product")
        steps = {item["label"]: "Pending" for item in configured_steps}
        first_step = next((item for item in configured_steps if item.get("code") == "lead_registration"),
                          configured_steps[0])
        steps[first_step["label"]] = "Completed"
        entry_step = next((item["label"] for item in configured_steps
                           if item.get("sort_order", 0) > first_step.get("sort_order", 0)),
                          application_stage.get("entry_substage"))
        stamp = now()
        values = {
            "lead_number": f"LD-{stamp:%Y%m%d}-{code}", "application_number": None,
            "branch_id": branch["id"], "branch_name_snapshot": branch["name"],
            "sourcing_employee_id": employee["id"], "sourcing_employee_name_snapshot": employee["full_name"],
            "sourcing_employee_code_snapshot": employee["employee_code"],
            "sourcing_employee_role_snapshot": employee["role_code"],
            "product_code": data.product_code, "sub_product_code": data.sub_product_code,
            "customer_name": data.customer_name.strip(), "mobile": data.mobile,
            "pan": data.pan.upper() if data.pan else None, "email": data.email,
            "date_of_birth": data.date_of_birth, "requested_amount": data.requested_amount,
            "tenure_months": data.tenure_months, "loan_purpose": data.loan_purpose,
            "source": data.source, "source_name_code": data.source_name_code,
            "remarks": data.remarks, "duplicate_override": override,
            "duplicate_override_reason_code": data.duplicate_override_reason_code,
            "duplicate_override_reason": data.duplicate_override_reason,
            "stage": "Application", "step": entry_step, "status": "Lead",
            "step_state": steps, "payload": payload, "sales_locked": False,
            "created_by": user, "created_at": stamp, "updated_at": stamp,
        }
        with database("los").begin() as connection:
            result = connection.execute(stages.insert().values(**values))
            case_id = result.inserted_primary_key[0]
            history_entry(connection, case_id, user, "LEAD_REGISTERED", None, "Lead Registration",
                          None, "Lead", {"duplicates": matches, "policy_version": product["version"]})
        publish_change(user, "application_lead", case_id, "CREATE", branch["id"], new_value=values, request=request)
        return {"id": case_id, **values, "possible_duplicates": matches}

    @router.get("/dedupe")
    def dedupe(mobile: str, product_code: str, pan: str | None = None,
               branch_id: int | None = None, user: int = Depends(actor_dependency)):
        if branch_id:
            ensure_branch(user, branch_id)
        query = select(stages).where(stages.c.deleted_at.is_(None),
            (stages.c.mobile == mobile) | (stages.c.pan == pan if pan else stages.c.id == -1))
        if branch_id:
            query = query.where(stages.c.branch_id == branch_id)
        with database("los").connect() as connection:
            matches = [dict(row) for row in connection.execute(query.order_by(
                stages.c.created_at.desc()).limit(50)).mappings()]
        active = [row for row in matches if row["product_code"] == product_code
                  and pan and row["pan"] == pan
                  and row["status"] not in {"Rejected", "Cancelled", "Closed"}]
        return {"matches": matches, "active_same_product_pan": active,
                "admin_override_required": bool(active)}

    class SourcingChangeInput(BaseModel):
        employee_id: int = Field(gt=0)
        reason: str = Field(min_length=3, max_length=500)

    @router.put("/cases/{case_id}/sourcing")
    def change_sourcing(case_id: int, data: SourcingChangeInput,
                        request: Request, user: int = Depends(actor_dependency)):
        employee_id, reason = data.employee_id, data.reason
        row = get_case(case_id, user, write=True)
        if not reason.strip():
            raise HTTPException(422, {"message": "Enter a reason to change the sourcing employee", "field": "reason"})
        employee = employee_snapshot(user, row["branch_id"], employee_id)
        if not employee:
            raise HTTPException(422, {"message": "Choose an active SM or BM in the same branch", "field": "employee_id"})
        old = {"employee_id": row["sourcing_employee_id"], "name": row["sourcing_employee_name_snapshot"],
               "employee_code": row["sourcing_employee_code_snapshot"], "role": row["sourcing_employee_role_snapshot"]}
        new = {"employee_id": employee["id"], "name": employee["full_name"],
               "employee_code": employee["employee_code"], "role": employee["role_code"]}
        with database("los").begin() as connection:
            connection.execute(stages.update().where(stages.c.id == case_id).values(
                sourcing_employee_id=employee["id"], sourcing_employee_name_snapshot=employee["full_name"],
                sourcing_employee_code_snapshot=employee["employee_code"],
                sourcing_employee_role_snapshot=employee["role_code"], updated_at=now()))
            history_entry(connection, case_id, user, "SOURCING_EMPLOYEE_CHANGED", row["step"], row["step"],
                row["status"], row["status"], {"old": old, "new": new}, reason.strip())
        publish_change(user, "application_sourcing", case_id, "UPDATE", row["branch_id"],
            old_value=old, new_value=new, reason=reason.strip(), request=request)
        return {"id": case_id, "sourcing_employee": new}

    @router.get("/leads/export.csv")
    def export_leads(branch_id: int | None = None, user: int = Depends(actor_dependency)):
        permitted = {item["id"] for item in accessible_branches(user)}
        roles = {item["code"] for item in identify(user)}
        if "SM" in roles and not roles.intersection({"BM", "ADMIN", "SUPER_ADMIN"}):
            workflow_master = table("los", "workflow_master")
            with database("los").connect() as connection:
                workflow_config = connection.scalar(select(workflow_master.c.configuration).where(workflow_master.c.id == 1)) or {}
            branch_wide = bool((workflow_config.get("application_stage_access") or {}).get("sm_branch_wide_access"))
            if not branch_wide:
                query = select(stages).where(stages.c.deleted_at.is_(None), stages.c.sourcing_employee_id == user)
            else:
                query = select(stages).where(stages.c.deleted_at.is_(None))
        else:
            query = select(stages).where(stages.c.deleted_at.is_(None))
        if branch_id:
            if branch_id not in permitted:
                raise HTTPException(403, "Branch access denied")
            query = query.where(stages.c.branch_id == branch_id)
        elif permitted:
            query = query.where(stages.c.branch_id.in_(permitted))
        with database("los").connect() as connection:
            rows = connection.execute(query.order_by(stages.c.created_at.desc())).mappings().all()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Lead", "Application", "Customer", "Mobile", "PAN", "Branch", "SM/BM",
            "Employee Code", "Role", "Product", "Amount", "Tenure", "Stage", "Step", "Status", "Created"])
        for row in rows:
            writer.writerow([row["lead_number"], row["application_number"], row["customer_name"],
                row["mobile"], row["pan"], row["branch_name_snapshot"], row["sourcing_employee_name_snapshot"],
                row["sourcing_employee_code_snapshot"], row["sourcing_employee_role_snapshot"],
                row["product_code"], row["requested_amount"], row["tenure_months"], row["stage"],
                row["step"], row["status"], row["created_at"]])
        return Response(content=output.getvalue(), media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=application_leads.csv"})

    @router.get("/leads")
    def list_leads(branch_id: int | None = None, sourcing_employee_id: int | None = None,
                   status: str | None = None, product_code: str | None = None,
                   source: str | None = None, search: str | None = None,
                   from_date: date | None = None, to_date: date | None = None,
                   page: int = 1, page_size: int = 25, user: int = Depends(actor_dependency)):
        permitted = {item["id"] for item in accessible_branches(user)}
        query = select(stages).where(stages.c.deleted_at.is_(None),
            visible_case_scope(user, permitted, branch_id))
        if sourcing_employee_id: query = query.where(stages.c.sourcing_employee_id == sourcing_employee_id)
        if status: query = query.where(stages.c.status == status)
        if product_code: query = query.where(stages.c.product_code == product_code)
        if source: query = query.where(stages.c.source == source)
        if from_date: query = query.where(stages.c.created_at >= datetime.combine(from_date, datetime.min.time()))
        if to_date: query = query.where(stages.c.created_at < datetime.combine(to_date, datetime.max.time()))
        if search:
            needle = f"%{search.strip()}%"
            query = query.where((stages.c.customer_name.like(needle)) | (stages.c.mobile.like(needle)) |
                (stages.c.pan.like(needle)) | (stages.c.application_number.like(needle)) | (stages.c.lead_number.like(needle)))
        page = max(1, page); page_size = min(100, max(1, page_size))
        with database("los").connect() as connection:
            total = connection.scalar(select(__import__("sqlalchemy").func.count()).select_from(query.subquery())) or 0
            rows = connection.execute(query.order_by(stages.c.created_at.desc())
                .offset((page-1)*page_size).limit(page_size)).mappings().all()
        return {"items": [dict(row) for row in rows], "page": page, "page_size": page_size, "total": total}

    @router.post("/leads/{case_id}/convert")
    def convert_lead(case_id: int, request: Request, data: dict, user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if row["application_number"] and row.get("legacy_application_id"):
            return {"id": case_id, "application_number": row["application_number"], "status": row["status"], **linked_customer(row)}
        try:
            get_application_product(row["product_code"], row["sub_product_code"])
        except ProductUnavailable as exc:
            raise HTTPException(409, "An approved product version is required before conversion. Check Masters > Products.") from exc
        year = date.today().year
        counters = table("los", "application_number_counters")
        legacy_application_id = None
        customer_code = None
        with database("los").begin() as connection:
            current = connection.execute(select(stages).where(stages.c.id == case_id).with_for_update()).mappings().one()
            if current["application_number"] and current.get("legacy_application_id"):
                return {"id": case_id, "application_number": current["application_number"],
                        "status": current["status"], **linked_customer(current, connection)}
            if current["sales_locked"]:
                raise HTTPException(423, "Sales Submission is complete")
            if current["application_number"]:
                # Compatibility for already-numbered legacy cases only.
                number = current["application_number"]
                customer_id = ensure_customer(current)
            else:
                if not any(item["code"] in {"BM", "SM", "ADMIN", "SUPER_ADMIN"}
                           for item in identify(user, current["branch_id"])):
                    raise HTTPException(403, "An active branch role is required to create the LOS case")
                profile, errors = validate_profile(data.get("profile") or (current.get("payload") or {}).get(
                    "customer_onboarding_draft", {}), current, get_city_by_pincode)
                if errors:
                    raise HTTPException(422, {"message": "Complete customer personal and address details before submission.",
                        "field_errors": [{"field": key, "message": value} for key, value in errors.items()]})
                # A PAN first captured during onboarding must not bypass the lead duplicate review.
                if not current["pan"]:
                    matches = connection.execute(select(stages).where(stages.c.pan == profile["pan"],
                        stages.c.id != case_id, stages.c.deleted_at.is_(None))).mappings().all()
                    if active_product_pan_matches(matches, current["product_code"], profile["pan"]):
                        raise HTTPException(409, "An active same-product PAN match exists. Resolve the duplicate lead before submission.")
                customer_id, customer_code = submit_customer_profile(current, profile)
                retained = {key: value for key, value in (current.get("payload") or {}).items()
                            if key != "customer_onboarding_draft"}
                retained["customer_onboarding_submitted"] = True
                connection.execute(stages.update().where(stages.c.id == case_id).values(
                    payload=retained, customer_name=profile["full_name"], pan=profile["pan"], email=profile["email"]))
                connection.execute(text("INSERT INTO application_number_counters (branch_id, product_code, `year`, `last_value`) VALUES (:branch, :product, :year, 0) ON DUPLICATE KEY UPDATE `last_value`=`last_value`"),
                    {"branch": current["branch_id"], "product": current["product_code"], "year": year})
                counter = connection.execute(select(counters).where(counters.c.branch_id == current["branch_id"],
                    counters.c.product_code == current["product_code"], counters.c.year == year).with_for_update()).mappings().one()
                next_value = counter["last_value"] + 1
                connection.execute(counters.update().where(counters.c.branch_id == current["branch_id"],
                    counters.c.product_code == current["product_code"], counters.c.year == year)
                    .values(last_value=next_value))
                branch_code = re.sub(r"[^A-Z0-9]", "", current["branch_name_snapshot"].upper())[:8] or str(current["branch_id"])
                product_code = re.sub(r"[^A-Z0-9]", "", current["product_code"].upper())[:8]
                number = f"{branch_code}-{product_code}-{year}-{next_value:06d}"
                old_step, old_status = current["step"], current["status"]
                step_state = dict(current["step_state"] or {})
                application_stage, _, _ = application_workflow(current["product_code"])
                configured_steps = application_stage.get("steps") or []
                lead_index = next((i for i, item in enumerate(configured_steps)
                                   if item.get("code") == "lead_registration"), 0)
                entry_step = configured_steps[min(lead_index + 1, len(configured_steps)-1)]["label"]
                step_state[old_step] = "Completed"
                step_state[entry_step] = "In Progress"
                connection.execute(stages.update().where(stages.c.id == case_id).values(
                    application_number=number, step=entry_step, status="Draft",
                    step_state=step_state, updated_at=now()))
                history_entry(connection, case_id, user, "LEAD_CONVERTED", old_step, "Application Entry",
                              old_status, "Draft", {"application_number": number})
            legacy_application_id = ensure_canonical_case(
                connection, {**current, "step": current["step"] if current["application_number"] else entry_step}, number, user, customer_id, now()
            )
            if customer_code is not None:
                # Existing downstream borrower fields are copied from the submitted customer profile.
                # The Borrower review remains a draft until the product's own rules are satisfied.
                values = {"payload": borrower_projection(profile), "completion_status": "DRAFT",
                          "updated_by": user, "updated_at": now()}
                previous = connection.execute(select(sections.c.id).where(
                    sections.c.case_id == case_id, sections.c.section_code == "borrower")).scalar_one_or_none()
                if previous:
                    connection.execute(sections.update().where(sections.c.id == previous).values(**values))
                else:
                    connection.execute(sections.insert().values(case_id=case_id, section_code="borrower", **values))
                canonical_sections = table("los", "application_sections")
                connection.execute(canonical_sections.insert().values(application_id=legacy_application_id,
                    section_code="borrower", **values))
        if not row["application_number"]:
            publish_change(user, "application", case_id, "CONVERT", current["branch_id"],
                           old_value={"status": current["status"]},
                           new_value={"application_number": number, "status": "Draft",
                                      "legacy_application_id": legacy_application_id}, request=request)
        return {"id": case_id, "application_number": number, "status": "Draft",
                "legacy_application_id": legacy_application_id, "customer_id": customer_id, "customer_code": customer_code}

    def case_queries(connection, row):
        if not row.get("legacy_application_id"):
            return []
        queries = table("los", "application_queries")
        return [dict(q) for q in connection.execute(select(queries).where(
            queries.c.application_id == row["legacy_application_id"]).order_by(queries.c.id.desc())).mappings()]

    def lock_case(connection, case_id):
        current = connection.execute(select(stages).where(
            stages.c.id == case_id).with_for_update()).mappings().one()
        if current["sales_locked"]:
            raise HTTPException(423, "Sales Submission is complete. Reload to view this case.")
        return dict(current)

    def intake_documents(connection, row):
        # The canonical copy receives Pre-Ops review decisions. Read that
        # decision by the same storage key and application ID, without
        # modifying or backfilling either document record.
        uploaded = [dict(item) for item in connection.execute(
            select(docs).where(docs.c.case_id == row["id"]).order_by(docs.c.uploaded_at.desc())).mappings()]
        canonical_by_key = {}
        if row.get("legacy_application_id"):
            canonical = table("los", "application_documents")
            canonical_by_key = {item["storage_key"]: item for item in connection.execute(
                select(canonical.c.storage_key, canonical.c.id, canonical.c.review_status).where(
                    canonical.c.application_id == row["legacy_application_id"])).mappings()}
        for item in uploaded:
            linked = canonical_by_key.get(item["storage_key"])
            item["canonical_id"] = linked["id"] if linked else None
            if linked and linked["review_status"]:
                item["review_status"] = linked["review_status"]
        return uploaded

    def refresh_entry(connection, row, product, user):
        case_id = row["id"]
        saved = {item["section_code"]: dict(item) for item in connection.execute(
            select(sections).where(sections.c.case_id == case_id)).mappings()}
        all_uploaded = [{**item, "category": item["document_code"]} for item in intake_documents(connection, row)]
        uploaded = [item for item in all_uploaded if is_case_checklist_evidence(item)]
        photos = connection.execute(select(psr_photos).where(psr_photos.c.case_id == case_id)).mappings().all()
        readiness = evaluate_application_rules(application_readiness_config(product),
            product_fields=row.get("payload") or {}, sections=saved, documents=uploaded,
            queries=case_queries(connection, row), photos=photos)
        append_master_party_readiness(readiness, product.get("document_checklist"), saved, all_uploaded)
        state = dict(row["step_state"] or {})
        if not row["application_number"]:
            return readiness, state, row["step"]
        workflow = application_workflow(row["product_code"])[0]
        labels = {step["code"]: step["label"] for step in workflow["steps"]}
        entry, sales = labels.get("application_entry"), labels.get("sales_submission")
        if not entry or not sales:
            raise HTTPException(409, "Configure Application Entry and Sales Submission in the workflow.")
        state[entry] = "Completed" if readiness["ready"] else "In Progress"
        for code, section in (("documents_upload", None), ("psr_upload", "psr")):
            if code not in labels:
                continue
            checks = [item for item in readiness["items"] if item.get("section_code") == section
                      and (section or item.get("document_code"))]
            complete = all(item["done"] for item in checks)
            if section:
                complete = (complete and saved.get(section, {}).get("completion_status") == "COMPLETE"
                            and psr_photos_complete(application_readiness_config(product).get("application_stage") or {}, photos))
            state[labels[code]] = "Completed" if complete else "In Progress"
        target = sales if readiness["ready"] else entry
        state[sales] = "In Progress" if readiness["ready"] else "Pending"
        connection.execute(stages.update().where(stages.c.id == case_id).values(
            step_state=state, step=target, updated_at=now()))
        if target != row["step"]:
            history_entry(connection, case_id, user, "STEP_CHANGED", row["step"], target,
                          row["status"], row["status"])
        if row.get("legacy_application_id"):
            summary = table("los", "los_summary")
            connection.execute(summary.update().where(summary.c.application_id == row["legacy_application_id"],
                summary.c.stage == "Application").values(sub_stage=target))
        return readiness, state, target

    @router.get("/cases/{case_id}")
    def detail(case_id: int, user: int = Depends(actor_dependency)):
        row = get_case(case_id, user)
        with database("los").connect() as connection:
            queries = case_queries(connection, row)
            sections_rows = connection.execute(select(sections).where(sections.c.case_id == case_id)).mappings().all()
            documents = intake_documents(connection, row)
            timeline = connection.execute(select(history).where(history.c.case_id == case_id)
                .order_by(history.c.created_at.desc())).mappings().all()
            psr_rows = connection.execute(select(psr_photos).where(psr_photos.c.case_id == case_id)
                .order_by(psr_photos.c.uploaded_at.desc())).mappings().all()
        try:
            product_master = get_application_product(row["product_code"], row["sub_product_code"])
        except ProductUnavailable as exc:
            reason = ("No approved product version is in effect for "
                      f"{row['product_code']} / {row['sub_product_code']}. "
                      "Ask the product administrator to check Masters > Products, then retry.")
            if row.get("application_number") or row.get("legacy_application_id"):
                raise HTTPException(409, reason) from exc
            # Only expose the existing lead. Never construct terms from an unapproved version.
            return {**row, "conversion_blocker": reason, "workflow_stages": [],
                    "product_configuration": {}, "sections": [], "document_checklist": [],
                    "application_readiness": {"ready": False, "items": [], "error": reason}}
        app_stage, _, master = application_workflow(row["product_code"])
        workflow_stages = master.get("stages") or []
        clocks = application_clocks(row, timeline, queries, app_stage, product_master.get("policies") or {}, now())
        branch_master = branch_snapshot(user, row["branch_id"])
        try:
            fee_breakup = calculate_fee_breakup({"application_id": case_id,
                "product_code": row["product_code"], "sub_product_code": row["sub_product_code"],
                "requested_amount": str(row["requested_amount"]), "selected_options": [], "actuals": {}})
        except (LookupError, ValueError):
            fee_breakup = None
        configuration = application_readiness_config(product_master)
        saved_sections = {item["section_code"]: dict(item) for item in sections_rows}
        readiness_documents = [{**dict(item), "category": item.get("document_code")} for item in documents if is_case_checklist_evidence(item)]
        application_readiness = evaluate_application_rules(configuration,
            product_fields=row.get("payload") or {}, sections=saved_sections, documents=readiness_documents, queries=queries, photos=psr_rows)
        append_master_party_readiness(application_readiness, product_master.get("document_checklist"), saved_sections, documents)
        return {**row, **linked_customer(row, include_profile=True), "product_configuration": configuration, "queries": queries, "application_clocks": clocks,
            "branch_name": branch_master.get("name") if branch_master else None,
            "product_name": product_master.get("product_name"),
            "fee_breakup": fee_breakup,
            "workflow_stages": workflow_stages,
            "document_checklist": product_master.get("document_checklist") or [],
            "post_sanction_documents": product_master.get("post_sanction_documents") or [],
            "document_requirements": application_document_requirements(product_master.get("document_checklist"),
                application_readiness, readiness_documents, product_master.get("document_configuration")),
            "application_readiness": application_readiness,
            "sections": [dict(x) for x in sections_rows],
            "documents": [{k:v for k,v in x.items() if k != "storage_key"} for x in documents],
            "timeline": [dict(x) for x in timeline], "psr_photos": [{key: value for key, value in dict(x).items() if key != "storage_key"} for x in psr_rows]}

    @router.put("/cases/{case_id}/sections/{section_code}")
    def save_section(case_id: int, section_code: str, data: dict, request: Request,
                     user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if row["sales_locked"]:
            raise HTTPException(423, "Application stage is locked after Sales Submission")
        payload = data.get("payload", data)
        code = section_code.lower()
        product_master = get_application_product(row["product_code"], row["sub_product_code"])
        app_rules = (product_master.get("configuration") or {}).get("application_stage") or {}
        section_rules = app_rules.get("sections") or {}
        rule = section_rules.get(code)
        if rule is None:
            raise HTTPException(422, "This section is not configured for the approved product")
        payload = data.get("payload", data)
        if payload.get("mobile") and not valid_mobile(str(payload["mobile"])):
            raise HTTPException(422, {"field": "mobile", "message": "Enter a valid 10-digit mobile number"})
        for key in rule.get("pincode_fields", []):
            if payload.get(key):
                lookup = get_city_by_pincode(str(payload[key]))
                if not lookup:
                    raise HTTPException(422, {"field": key, "message": "Enter a serviceable pincode."})
        completion_status = data.get("completion_status", "DRAFT")
        if completion_status not in {"DRAFT", "COMPLETE"}:
            raise HTTPException(422, "Completion status must be DRAFT or COMPLETE")
        if code == "communication":
            nominee_policy = app_rules.get("nominee") or {}
            selected_party_id = str(payload.get("nominee_party_id") or "").strip()
            if payload.get("nominee_selection") == "OTHER":
                payload["nominee_party_id"] = ""
                payload["nominee_party_type"] = ""
                selected_party_id = ""
            if selected_party_id:
                with database("los").connect() as connection:
                    party_section = connection.execute(select(sections.c.payload).where(
                        sections.c.case_id == case_id,
                        sections.c.section_code == "co_applicants_guarantors")).scalar_one_or_none() or {}
                matching_party = next((item for item in application_parties(party_section)
                                       if item["party_id"] == selected_party_id), None)
                if not matching_party:
                    raise HTTPException(422, {"message": "Choose an existing co-applicant or guarantor.",
                        "field_errors": [{"field": "nominee_selection", "message": "This party is no longer available. Choose again."}]})
                payload["nominee_party_type"] = matching_party["party_type"]
                payload["nominee_selection"] = "PARTY"
            if completion_status == "COMPLETE":
                nominee_errors = validate_nominee(payload, nominee_policy, now().date())
                channels = payload.get("communication_channels") or []
                configured_channels = {str(item).casefold() for item in
                    ((app_rules.get("communication") or {}).get("channels") or [])}
                if configured_channels and any(str(item).casefold() not in configured_channels for item in channels):
                    nominee_errors.append({"field": "communication_channels",
                        "message": "Choose only configured communication channels."})
                languages = {str(item).casefold() for item in
                    ((app_rules.get("communication") or {}).get("languages") or [])}
                if payload.get("communication_language") and languages and str(payload["communication_language"]).casefold() not in languages:
                    nominee_errors.append({"field": "communication_language",
                        "message": "Choose a configured communication language."})
                if nominee_errors:
                    raise HTTPException(422, {"message": "Review nominee and communication preferences.",
                        "field_errors": nominee_errors})
        if completion_status == "COMPLETE":
            rule = section_validation_rule(product_master.get("configuration") or {}, code, rule)
            missing = missing_required_fields(rule, payload)
            if missing:
                raise HTTPException(422, {"message": "Complete the mandatory fields before saving this tab",
                                          "missing_fields": missing})
        existing = None
        with database("los").begin() as connection:
            row = lock_case(connection, case_id)
            existing = connection.execute(select(sections).where(sections.c.case_id == case_id,
                sections.c.section_code == code).with_for_update()).mappings().one_or_none()
            if code == "borrower" and existing and (row.get("payload") or {}).get("customer_onboarding_submitted"):
                previous_payload = existing["payload"] or {}
                identity_fields = ("full_name", "mobile", "email", "pan", "date_of_birth")
                if any(key in payload and payload[key] != previous_payload.get(key) for key in identity_fields):
                    raise HTTPException(422, {"message": "Submitted customer identity is read-only. Request an authorised correction.",
                        "field_errors": [{"field": key, "message": "Submitted customer identity is locked"}
                            for key in identity_fields if key in payload and payload[key] != previous_payload.get(key)]})
                payload = {**previous_payload, **payload}
            values = {"payload": payload, "completion_status": completion_status,
                      "updated_by": user, "updated_at": now()}
            if existing:
                connection.execute(sections.update().where(sections.c.id == existing["id"]).values(**values))
            else:
                connection.execute(sections.insert().values(case_id=case_id, section_code=code, **values))
            if code == "co_applicants_guarantors":
                communication_row = connection.execute(select(sections).where(
                    sections.c.case_id == case_id, sections.c.section_code == "communication").with_for_update()).mappings().one_or_none()
                if communication_row:
                    communication_payload = dict(communication_row["payload"] or {})
                    referenced_id = str(communication_payload.get("nominee_party_id") or "")
                    party = next((item for item in application_parties(payload)
                                  if item["party_id"] == referenced_id), None)
                    if party:
                        communication_payload = sync_nominee_from_party(communication_payload, party)
                    elif referenced_id:
                        communication_payload.update({"nominee_party_id": "", "nominee_party_type": "",
                            "nominee_selection": "", "nominee_name": "", "nominee_date_of_birth": "",
                            "nominee_relation": "", "nominee_mobile": "", "nominee_address": ""})
                    communication_status = communication_row["completion_status"]
                    if not party and referenced_id or validate_nominee(communication_payload,
                            app_rules.get("nominee") or {}, now().date()):
                        communication_status = "DRAFT"
                    connection.execute(sections.update().where(sections.c.id == communication_row["id"]).values(
                        payload=communication_payload, completion_status=communication_status,
                        updated_by=user, updated_at=now()))
                    if row.get("legacy_application_id"):
                        canonical_sections = table("los", "application_sections")
                        canonical_row = connection.execute(select(canonical_sections).where(
                            canonical_sections.c.application_id == row["legacy_application_id"],
                            canonical_sections.c.section_code == "communication").with_for_update()).mappings().one_or_none()
                        canonical_values = {"payload": communication_payload,
                            "completion_status": communication_status, "updated_by": user, "updated_at": now()}
                        if canonical_row:
                            connection.execute(canonical_sections.update().where(
                                canonical_sections.c.id == canonical_row["id"]).values(**canonical_values))
                        else:
                            connection.execute(canonical_sections.insert().values(
                                application_id=row["legacy_application_id"], section_code="communication",
                                **canonical_values))
            readiness, state, next_step = refresh_entry(connection, row, product_master, user)
            if row.get("legacy_application_id"):
                canonical_sections = table("los", "application_sections")
                legacy_section = connection.execute(select(canonical_sections).where(
                    canonical_sections.c.application_id == row["legacy_application_id"],
                    canonical_sections.c.section_code == code,
                ).with_for_update()).mappings().one_or_none()
                legacy_values = {"payload": payload, "completion_status": completion_status,
                                 "updated_by": user, "updated_at": now()}
                if legacy_section:
                    connection.execute(canonical_sections.update().where(
                        canonical_sections.c.id == legacy_section["id"]
                    ).values(**legacy_values))
                else:
                    connection.execute(canonical_sections.insert().values(
                        application_id=row["legacy_application_id"], section_code=code,
                        **legacy_values))
        publish_change(user, "application_section", case_id, "UPDATE", row["branch_id"],
                       old_value=dict(existing) if existing else None, new_value={code: payload}, request=request)
        return {"case_id": case_id, "section_code": code, "completion_status": values["completion_status"],
                "application_readiness": readiness, "next_step": next_step, "step_state": state}

    @router.post("/cases/{case_id}/documents", status_code=201)
    async def upload_document(case_id: int, file: UploadFile = File(...),
        document_code: str = Form(...), password_protected: bool = Form(False),
        received_physically: bool = Form(False), party_reference: str | None = Form(None), request: Request = None,
        user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if row["sales_locked"]:
            raise HTTPException(423, "Application stage is locked after Sales Submission")
        product_master = get_application_product(row["product_code"], row["sub_product_code"])
        checklist = product_master["document_checklist"]
        specification = next((item for item in checklist if item.get("document_code") == document_code
            or item.get("code") == document_code), None)
        if not specification:
            raise HTTPException(422, {"field": "document_code", "message": "Document is not in this product's approved checklist"})
        content = await file.read()
        max_size_mb = specification.get("max_size_mb")
        formats = {str(value).lower().lstrip(".") for value in (specification.get("allowed_formats") or [])}
        if max_size_mb is None or Decimal(str(max_size_mb)) <= 0 or not formats:
            raise HTTPException(409, "Document format and size limits are missing from the approved checklist")
        limit = int(Decimal(str(max_size_mb)) * 1024 * 1024)
        extension = (file.filename or "").rsplit(".", 1)[-1].lower()
        if not content or extension not in formats or len(content) > limit:
            raise HTTPException(422, {"field": "file", "message": "File format or size is outside the approved checklist"})
        digest = hashlib.sha256(content).hexdigest()
        from app.modules.los.services.document_storage import put_private_object
        safe_filename = (file.filename or "upload")[-160:]
        stamp = now()
        with database("los").begin() as connection:
            row = lock_case(connection, case_id)
            payload = connection.scalar(select(sections.c.payload).where(sections.c.case_id == case_id,
                sections.c.section_code == "co_applicants_guarantors"))
            reference = validate_document_party(party_reference, payload) if isinstance(party_reference, str) else None
            validate_master_party(specification, reference, payload)
            if reference and "party_reference" not in docs.c:
                raise HTTPException(503, "Apply the LOS document-party migration before tagging new evidence.")
            storage_key = put_private_object(f"application/{case_id}/{uuid.uuid4().hex}_{safe_filename}", content,
                                             file.content_type or "application/octet-stream")
            result = connection.execute(docs.insert().values(case_id=case_id, document_code=document_code,
                file_name=file.filename or "upload", mime_type=file.content_type or "application/octet-stream",
                size_bytes=len(content), sha256=digest, storage_key=storage_key,
                password_protected=password_protected, received_physically=received_physically,
                review_status="PENDING", uploaded_by=user, uploaded_at=stamp,
                **({"party_reference": reference} if reference else {})))
            doc_id = result.inserted_primary_key[0]
            if row.get("legacy_application_id"):
                canonical_documents = table("los", "application_documents")
                connection.execute(canonical_documents.insert().values(
                    application_id=row["legacy_application_id"], stage="Application",
                    sub_stage="Documents Upload", category=document_code,
                    file_name=file.filename or "upload", storage_key=storage_key,
                    mime_type=file.content_type or "application/octet-stream",
                    size_bytes=len(content), sha256=digest, review_status="PENDING",
                    uploaded_by=user, uploaded_at=stamp,
                    **({"party_reference": reference} if reference else {}),
                ))
            readiness, _, target = refresh_entry(connection, row, product_master, user)
            history_entry(connection, case_id, user, "DOCUMENT_UPLOADED", row["step"], row["step"],
                          row["status"], row["status"], {"document_id": doc_id, "document_code": document_code, "party_reference": reference})
        publish_change(user, "application_document", doc_id, "UPLOAD", row["branch_id"],
                       new_value={"document_code": document_code, "sha256": digest, "size_bytes": len(content), "party_reference": reference}, request=request)
        event_bus.publish("los.document.scan.requested", 1, __import__(
            "app.modules.los.events.contracts", fromlist=["DocumentScanRequestedV1"]
        ).DocumentScanRequestedV1(document_id=doc_id, storage_key=storage_key, sha256=digest))
        return {"id": doc_id, "document_code": document_code, "sha256": digest, "party_reference": reference,
                "uploaded_at": stamp.isoformat(), "application_readiness": readiness}

    @router.post("/cases/{case_id}/psr/photos", status_code=201)
    async def upload_psr_photos(case_id: int, files: list[UploadFile] = File(...),
        photo_types: list[str] = Form(...), latitude: Decimal | None = Form(None),
        longitude: Decimal | None = Form(None), captured_at: datetime | None = Form(None), request: Request = None,
        user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if row["sales_locked"]:
            raise HTTPException(423, "Application stage is locked after Sales Submission")
        product_master = get_application_product(row["product_code"], row["sub_product_code"])
        config = product_master.get("configuration") or {}
        app_config = config.get("application_stage") or {}
        allowed = {str(value).lower().lstrip(".") for value in app_config.get("psr_photo_allowed_formats", [])}
        max_mb = app_config.get("psr_photo_max_size_mb")
        min_count = app_config.get("psr_photo_min_count")
        max_count = app_config.get("psr_photo_max_count")
        required_types = {str(value).strip().lower() for value in app_config.get("psr_photo_required_types", [])}
        configured_formats = {"jpg", "jpeg", "png"}
        try:
            max_mb = float(max_mb)
            min_count = int(min_count)
            max_count = int(max_count)
        except (TypeError, ValueError):
            max_mb = 0
            min_count = 0
            max_count = 0
        if (not allowed or not allowed.issubset(configured_formats) or max_mb <= 0 or
                min_count < 1 or max_count < min_count or not required_types):
            raise HTTPException(409, "PSR photo upload settings are missing. Ask an administrator to configure this product.")
        max_bytes = int(max_mb * 1024 * 1024)
        if len(photo_types) != len(files):
            raise HTTPException(422, {"message":"Select a photo type for every selected image.",
                "photo_errors":[{"index":index,"field":"photo_type","message":"Choose this photo's type."}
                    for index in range(min(len(files), len(photo_types)), len(files))]})
        if app_config.get("psr_photo_geo_tag_required", False):
            if latitude is None or longitude is None:
                raise HTTPException(422, {"message":"Location is required for PSR photos.","field":"latitude"})
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                raise HTTPException(422, {"message":"Geo coordinates are outside valid ranges.","field":"latitude"})
        if app_config.get("psr_photo_timestamp_required", False) and captured_at is None:
            raise HTTPException(422, {"message":"Capture date and time are required for PSR photos.","field":"captured_at"})
        with database("los").connect() as connection:
            existing_photos = connection.execute(select(psr_photos.c.photo_type).where(
                psr_photos.c.case_id == case_id)).mappings().all()
        total_count = len(existing_photos) + len(files)
        if total_count < int(min_count):
            raise HTTPException(422, {"message":f"Upload at least {int(min_count)} PSR photos.","field":"files"})
        if total_count > int(max_count):
            raise HTTPException(422, {"message":f"You can upload up to {int(max_count)} PSR photos in total.","field":"files"})
        selected_types = [str(value).strip().lower() for value in photo_types]
        type_errors = [{"index":index,"field":"photo_type","message":"Choose one of the configured photo types."}
            for index,value in enumerate(selected_types) if value not in required_types]
        existing_types = {str(item["photo_type"]).lower() for item in existing_photos if item["photo_type"]}
        missing_types = sorted(required_types - existing_types - set(selected_types))
        if type_errors or missing_types:
            raise HTTPException(422, {"message":"Select the required PSR photo types before upload.",
                "photo_errors":type_errors,"missing_photo_types":missing_types})
        from app.modules.los.services.document_storage import put_private_object
        prepared = []
        photo_errors = []
        for index, file in enumerate(files):
            content = await file.read()
            ext = (file.filename or "").rsplit(".", 1)[-1].lower()
            if ext not in allowed:
                photo_errors.append({"index":index,"field":"file","message":"Use JPG, JPEG or PNG."})
                continue
            if len(content) > max_bytes:
                photo_errors.append({"index":index,"field":"file","message":f"This image is larger than {max_mb} MB."})
                continue
            signature_ok = ((ext in {"jpg","jpeg"} and file.content_type == "image/jpeg" and content.startswith(bytes([255, 216, 255]))) or
                (ext == "png" and file.content_type == "image/png" and content.startswith(bytes([137, 80, 78, 71, 13, 10, 26, 10]))))
            if not signature_ok:
                photo_errors.append({"index":index,"field":"file","message":"The file contents do not match a supported JPG or PNG image."})
                continue
            prepared.append((file, content, selected_types[index]))
        if photo_errors:
            raise HTTPException(422, {"message":"One or more PSR photos need attention.","photo_errors":photo_errors})
        saved = []
        with database("los").begin() as connection:
            row = lock_case(connection, case_id)
            current = connection.execute(select(psr_photos.c.id).where(
                psr_photos.c.case_id == case_id)).all()
            if len(current) + len(prepared) > max_count:
                raise HTTPException(422, {"field": "files", "message": "Photo limit reached. Refresh and retry."})
            events = []
            for file, content, photo_type in prepared:
                digest = hashlib.sha256(content).hexdigest()
                key = put_private_object("application/{}/psr/{}_{}".format(case_id, uuid.uuid4().hex,
                    file.filename or "visit-photo"), content, file.content_type or "application/octet-stream")
                stamp = now()
                result = connection.execute(psr_photos.insert().values(case_id=case_id,
                    file_name=file.filename or "visit-photo", mime_type=file.content_type,
                    photo_type=photo_type,
                    size_bytes=len(content), sha256=digest, storage_key=key, latitude=latitude,
                    longitude=longitude, captured_at=captured_at.replace(tzinfo=None) if captured_at else None,
                    uploaded_by=user, uploaded_at=stamp))
                photo_id = result.inserted_primary_key[0]
                history_entry(connection, case_id, user, "PSR_PHOTO_UPLOADED", row["step"], row["step"],
                    row["status"], row["status"], {"photo_id": photo_id, "sha256": digest,
                    "latitude": str(latitude) if latitude is not None else None,
                    "longitude": str(longitude) if longitude is not None else None,
                    "captured_at": captured_at.isoformat() if captured_at else None})
                events.append((photo_id, digest, content, key, file, photo_type, stamp))
            refresh_entry(connection, row, product_master, user)
        for photo_id, digest, content, key, file, photo_type, stamp in events:
            publish_change(user, "psr_photo", photo_id, "UPLOAD", row["branch_id"],
                new_value={"sha256": digest, "latitude": str(latitude) if latitude is not None else None,
                    "longitude": str(longitude) if longitude is not None else None,
                    "captured_at": captured_at.isoformat() if captured_at else None}, request=request)
            from app.modules.los.events.contracts import DocumentScanRequestedV1
            event_bus.publish("los.document.scan.requested", 1, DocumentScanRequestedV1(
                document_id=photo_id, storage_key=key, sha256=digest))
            saved.append({"id": photo_id, "file_name": file.filename, "photo_type":photo_type, "sha256": digest,
                          "captured_at": captured_at.isoformat() if captured_at else None,
                          "latitude": str(latitude) if latitude is not None else None,
                          "longitude": str(longitude) if longitude is not None else None,
                          "uploaded_at": stamp.isoformat()})
        return {"items": saved}

    @router.get("/cases/{case_id}/psr/photos/{photo_id}")
    def download_psr_photo(case_id: int, photo_id: int, user: int = Depends(actor_dependency)):
        get_case(case_id, user)
        with database("los").connect() as connection:
            photo = connection.execute(select(psr_photos).where(
                psr_photos.c.id == photo_id, psr_photos.c.case_id == case_id
            )).mappings().one_or_none()
        if photo is None:
            raise HTTPException(404, "PSR photo not found")
        from app.modules.los.services.document_storage import get_private_object
        try:
            content, content_type = get_private_object(photo["storage_key"])
        except FileNotFoundError as exc:
            raise HTTPException(404, "Private PSR photo object not found") from exc
        return Response(content=content, media_type=content_type,
            headers={"Content-Disposition": 'inline; filename="{}"'.format(photo["file_name"])})

    @router.get("/cases/{case_id}/documents/{document_id}/download")
    def download_document(case_id: int, document_id: int, user: int = Depends(actor_dependency)):
        get_case(case_id, user)
        with database("los").connect() as connection:
            item = connection.execute(select(docs).where(docs.c.id == document_id,
                docs.c.case_id == case_id)).mappings().one_or_none()
        if item is None:
            raise HTTPException(404, "Document not found")
        from app.modules.los.services.document_storage import get_private_object
        try:
            content, content_type = get_private_object(item["storage_key"])
        except FileNotFoundError as exc:
            raise HTTPException(404, "Private document object not found") from exc
        return Response(content=content, media_type=content_type,
            headers={"Content-Disposition": 'inline; filename="{}"'.format(item["file_name"])})

    @router.post("/cases/{case_id}/submit")
    def submit(case_id: int, request: Request, user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if not row["application_number"]:
            raise HTTPException(409, "Convert the lead to an application first")
        if not row.get("legacy_application_id"):
            customer_id = ensure_customer(row)
            with database("los").begin() as connection:
                current = connection.execute(select(stages).where(
                    stages.c.id == case_id).with_for_update()).mappings().one()
                row["legacy_application_id"] = ensure_canonical_case(
                    connection, dict(current), current["application_number"], user,
                    customer_id, now())
        if row["sales_locked"]:
            raise HTTPException(409, "Application has already been submitted")
        product_config = get_application_product(row["product_code"], row["sub_product_code"])
        if not (product_config["configuration"].get("application_stage") or {}).get("mandatory_sections"):
            raise HTTPException(409, "Configure mandatory Application tabs in the product master.")
        application_stage, pre_ops_stage, _ = application_workflow(row["product_code"])
        sales_step = workflow_step(row["product_code"], "sales_submission")
        if not sales_step:
            raise HTTPException(409, "Configure Sales Submission in the workflow.")
        stamp = now()
        next_stage_step = (pre_ops_stage.get("steps") or [{}])[0].get("label")
        if not next_stage_step:
            raise HTTPException(503, "Pre-Ops entry step is not configured")
        tat_key = (pre_ops_stage.get("steps") or [{}])[0].get("tat_policy_key")
        tat_value = (product_config.get("policies") or {}).get(tat_key, {}).get("value") if tat_key else None
        tat_hours = Decimal(str(tat_value or 0))
        due_at = add_working_hours(stamp, float(tat_hours), row["branch_id"]) if tat_hours else None
        canonical_summary = table("los", "los_summary")
        canonical_history = table("los", "stage_history")
        with database("los").begin() as connection:
            row = lock_case(connection, case_id)
            readiness, state, old_step = refresh_entry(connection, row, product_config, user)
            missing = [rule for rule in readiness["items"] if not rule["done"]]
            steps = [step["label"] for step in application_stage["steps"] if step.get("mandatory")
                     and step["code"] != "sales_submission" and state.get(step["label"]) != "Completed"]
            if not readiness["ready"] or steps:
                raise HTTPException(409, {"message": "Complete pending checks before Sales Submission.",
                    "missing_steps": steps, "field_errors": [{"field": rule.get("field_key") or rule["field"],
                    "message": rule["error"]} for rule in missing]})
            state[sales_step["label"]] = "Completed"
            connection.execute(stages.update().where(stages.c.id == case_id).values(
                step=next_stage_step, stage="Pre-Ops", status="Submitted", step_state=state,
                sales_locked=True, submitted_at=stamp, updated_at=stamp, pre_ops_due_at=due_at,
                pre_ops_tat_hours=tat_hours if tat_hours else None, pre_ops_tat_policy_key=tat_key))
            history_entry(connection, case_id, user, "SALES_SUBMITTED", old_step, next_stage_step,
                row["status"], "Submitted", {"submitted_at": stamp.isoformat()})
            summary_row = connection.execute(select(canonical_summary).where(
                canonical_summary.c.application_id == row["legacy_application_id"]
            ).with_for_update()).mappings().one_or_none()
            if summary_row is None:
                raise HTTPException(409, "Canonical LOS case summary is unavailable")
            elapsed = max(0, int((stamp - summary_row["stage_entered_at"]).total_seconds()))
            connection.execute(canonical_summary.update().where(
                canonical_summary.c.application_id == row["legacy_application_id"]
            ).values(stage="Pre-Ops", sub_stage=next_stage_step, status="Submitted",
                     assignee_user_id=None, stage_entered_at=stamp))
            connection.execute(canonical_history.insert().values(
                application_id=row["legacy_application_id"], actor_id=user,
                from_stage=summary_row["stage"], to_stage="Pre-Ops",
                remarks="Sales Submission", elapsed_seconds=elapsed, created_at=stamp,
            ))
        publish_change(user, "application", case_id, "SALES_SUBMIT", row["branch_id"],
            old_value={"stage": row["stage"], "status": row["status"]},
            new_value={"stage": "Pre-Ops", "status": "Submitted", "pre_ops_due_at": str(due_at)},
            request=request)
        from app.modules.los.events.contracts import SalesSubmittedV1
        event_bus.publish("los.application.sales_submitted", 1, SalesSubmittedV1(
            case_id=case_id, application_number=row["application_number"], branch_id=row["branch_id"],
            product_code=row["product_code"], submitted_by=user, occurred_at=stamp.isoformat(),
            pre_ops_due_at=due_at.isoformat() if due_at else None))
        try:
            from app.modules.los.services.allocation_service import allocate_stage_entry
            allocate_stage_entry(row["legacy_application_id"], "Pre-Ops", "Application",
                row["branch_id"], entered_at=stamp)
        except Exception:
            logger.exception("Pre-Ops auto allocation failed application_id=%s", row["legacy_application_id"])
        assigned = employee_snapshot(user, row["branch_id"], row["sourcing_employee_id"])
        recipient = (assigned or {}).get("email") or (assigned or {}).get("mobile")
        if recipient:
            channel = "EMAIL" if (assigned or {}).get("email") else "SMS"
            event_bus.publish(NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION,
                NotificationRequestedV1(event_id=str(uuid.uuid4()),
                    event_name="los.application.sales_submitted", channel=channel,
                    language="English", recipient=recipient,
                    variables={"application_number": row["application_number"],
                               "branch": row["branch_name_snapshot"], "stage": "Pre-Ops"}))
        return {"id": case_id, "application_number": row["application_number"], "stage": "Pre-Ops",
                "step": next_stage_step, "status": "Submitted", "pre_ops_due_at": due_at.isoformat() if due_at else None}

    @router.get("/tasks")
    def my_tasks(branch_id: int | None = None, user: int = Depends(actor_dependency)):
        allowed = {item["id"] for item in accessible_branches(user)}
        query = select(stages).where(stages.c.deleted_at.is_(None),
            stages.c.sales_locked.is_(False), stages.c.status.in_({"Lead", "Draft"}),
            visible_case_scope(user, allowed, branch_id))
        with database("los").connect() as connection:
            rows = connection.execute(query.order_by(stages.c.created_at)).mappings().all()
        items = []
        for row in rows:
            stage, pre_ops, _ = application_workflow(row["product_code"])
            configured = next((step for group in (stage, pre_ops) for step in group.get("steps", [])
                               if step.get("label") == row["step"]), None)
            roles = actor_role(user, row["branch_id"])
            owner = configured.get("owner_role") if configured else None
            if not roles.intersection({"ADMIN", "SUPER_ADMIN"}) and not matches_step_owner(owner, roles):
                continue
            items.append(dict(row) | {"age_hours": round((now()-row["created_at"]).total_seconds()/3600, 1),
                                      "owner_role": owner})
        return {"items": items}

    return router
