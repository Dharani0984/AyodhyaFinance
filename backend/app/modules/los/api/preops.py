"""Pre-Ops workspaces and readiness endpoints for the LOS case page."""
from datetime import datetime, timezone
from contextlib import nullcontext
from decimal import Decimal
import hashlib
import json
import os
import uuid

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.modules.los.services.document_parties import master_party_requirements, borrower_requirement
from app.modules.los.services.application_queries import lock_query_case, require_no_blocking_queries
from sqlalchemy import func, select

from app.modules.audit.public import make_event, publish_event
from app.modules.integration_adapter.public import (
    check_cersai, check_negative_list, pull_credit_bureau, selected_mock_outcome,
    verify_aadhaar, verify_bank_account, verify_pan,
)
from app.modules.masters.public import get_reason_code, list_reason_codes
from app.modules.product_policy.public import get_application_product
from app.shared.db import database, table
from app.modules.los.services import stage_move
from app.modules.identity_org.public import los_role_codes
from app.shared.rule_registry import evaluate_preops_readiness
from app.modules.los.services.borrower_identity import current_borrower_address, normalize_birth_date


def merge_manual_kyc_result(previous, status, remarks, user, timestamp):
    """Keep provider evidence while recording the officer's final audited decision."""
    previous = dict(previous or {})
    result = dict(previous)
    result.update({"status": status, "remarks": remarks.strip(), "verified_by": user,
                   "verified_at": timestamp,
                   "officer_confirmation": {"status": status, "remarks": remarks.strip(),
                                             "verified_by": user, "verified_at": timestamp}})
    result.setdefault("verification_mode", "MANUAL")
    return result


def configured_kyc_provider(product_configuration, check):
    settings = (product_configuration or {}).get("kyc_providers") or {}
    return settings.get(check, "mock")


def merge_verified_borrower_values(borrower, check, verified_values):
    """Persist only verification outputs needed by document generation; Aadhaar is masked."""
    borrower = dict(borrower or {})
    verified = dict(borrower.get("kyc_verified") or {})
    safe_values = dict(verified_values or {})
    if check == "aadhaar":
        last_four = "".join(character for character in str(safe_values.get("aadhaar_last_four") or "") if character.isdigit())[-4:]
        safe_values = {"aadhaar_last_four": f"XXXX{last_four}"} if last_four else {}
    else:
        allowed = {"pan": {"pan", "full_name", "date_of_birth"},
            "address": {"current_address"}, "bank_account": {"bank_name", "account_last_four"}}
        safe_values = {key: value for key, value in safe_values.items()
            if key in allowed.get(check, set()) and value is not None and str(value).strip()}
    verified.update(safe_values)
    borrower["kyc_verified"] = verified
    for key in ("full_name", "pan", "current_address", "date_of_birth"):
        if safe_values.get(key):
            borrower[key] = safe_values[key]
    return borrower


def create_preops_router(actor_dependency, identify, branch_access, case_loader, move_case, workflow_substage):
    router = APIRouter(prefix="/api/branches/{branch}/cases/{number}/preops", tags=["Pre-Ops"])

    def now():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def ops_user(user, branch):
        return branch_access(user, branch, {"PREOPS", "ADMIN", "SUPER_ADMIN"})

    def read_user(user, branch):
        return branch_access(user, branch)

    def roles(user, branch):
        return los_role_codes(user, branch)

    def get_state(application_id, connection=None):
        states = table("los", "preops_case_state")
        with (nullcontext(connection) if connection is not None else database("los").connect()) as connection:
            row = connection.execute(select(states).where(states.c.application_id == application_id)).mappings().one_or_none()
        return dict(row) if row else {"application_id": application_id, "kyc_consent": {}, "kyc_results": {},
                                      "screening": {}, "completed_steps": [], "step_state": {}}

    def save_state(record, user, *, consent=None, kyc=None, screening=None, completed=None, step_state=None):
        states = table("los", "preops_case_state")
        current = get_state(record["id"])
        values = {"kyc_consent": consent if consent is not None else current.get("kyc_consent") or {},
                  "kyc_results": kyc if kyc is not None else current.get("kyc_results") or {},
                  "screening": screening if screening is not None else current.get("screening") or {},
                  "completed_steps": completed if completed is not None else current.get("completed_steps") or [],
                  "step_state": step_state if step_state is not None else current.get("step_state") or {},
                  "updated_by": user, "updated_at": now()}
        with database("los").begin() as connection:
            exists = connection.execute(select(states.c.application_id).where(states.c.application_id == record["id"])).first()
            if exists:
                connection.execute(states.update().where(states.c.application_id == record["id"]).values(**values))
            else:
                connection.execute(states.insert().values(application_id=record["id"], **values))
        return values

    def negative_list_is_enabled(record):
        product = workflow_product_config(record)
        return product.get("negative_list_enabled", True) is not False

    def workflow_product_config(record):
        workflow = table("los", "workflow_master")
        with database("los").connect() as connection:
            configuration = connection.execute(select(workflow.c.configuration).where(
                workflow.c.id == 1)).scalar_one_or_none() or {}
        configured = (configuration.get("products") or {}).get(record.get("product_code"), {})
        snapshot = record.get("configuration") or {}
        if snapshot.get("kyc_providers") or snapshot.get("verification_checks"):
            configured = {**snapshot, **configured}
        return configured

    def require_kyc_provider(record, check):
        provider = configured_kyc_provider(workflow_product_config(record), check)
        if provider in (None, "none", "NONE", ""):
            raise HTTPException(409, f"KYC Verification · {check.replace('_', ' ').title()} is set to manual verification in Workflow master")
        if provider not in {"mock", "adapter"}:
            raise HTTPException(422, f"KYC Verification · Unsupported provider setting for {check}")
        return provider

    def load_context(record, state, connection=None):
        docs = table("los", "application_documents")
        queries = table("los", "application_queries")
        with (nullcontext(connection) if connection is not None else database("los").connect()) as connection:
            all_document_rows = connection.execute(select(docs).where(docs.c.application_id == record["id"])).mappings().all()
            document_rows = [row for row in all_document_rows if row.get("party_reference") in (None, "BORROWER")]
            open_queries = connection.scalar(select(func.count()).select_from(queries).where(
                queries.c.application_id == record["id"], queries.c.status.in_(["OPEN", "RESPONDED", "REOPENED"]))) or 0
        config = record.get("configuration") or {}
        checklist = record.get("document_checklist") or config.get("document_checklist") or []
        required = set(config.get("required_documents") or [])
        required.update(item.get("document_code") or item.get("code") for item in checklist if borrower_requirement(item))
        required.discard(None)
        accepted = {row["category"] for row in document_rows if row["review_status"] == "VERIFIED"}
        screening = state.get("screening") or {}
        screening = dict(screening) | {"cersai_enabled": bool(config.get("cersai_enabled", False)),
                                       "negative_list_enabled": negative_list_is_enabled(record)}
        party_requirements = master_party_requirements(checklist, (record.get("sections") or {}).get("co_applicants_guarantors"), all_document_rows, verified=True)
        return {"required_documents": sorted(required), "accepted_documents": sorted(accepted),
                "party_requirements": party_requirements,
                "consent_recorded": bool((state.get("kyc_consent") or {}).get("consented_at")),
                "kyc_results": state.get("kyc_results") or {}, "screening": screening,
                "open_query_count": open_queries}

    def readiness_for(record, step, connection=None):
        state = get_state(record["id"], connection)
        return evaluate_preops_readiness(step, load_context(record, state, connection))

    def audit(user, record, action, old_value=None, new_value=None, reason=None):
        role = ",".join(sorted(roles(user, record["branch_id"]))) or "UNKNOWN"
        publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user, actor_name=f"Employee {user}",
            actor_role=role, occurred_at=now().isoformat(), module="los", entity="application",
            entity_id=str(record["id"]), action=action, branch_id=record["branch_id"],
            old_value=old_value or {}, new_value=new_value or {}, reason=reason))

    def require_consent(record):
        consent = get_state(record["id"]).get("kyc_consent") or {}
        if not consent.get("consented_at") or consent.get("source") != "CUSTOMER":
            raise HTTPException(409, "KYC Verification tab · Capture customer consent before provider calls")

    def require_current_preops_step(record, expected, user):
        if record.get("stage_move_open"):
            raise HTTPException(409, "Complete Stage Move before normal verification steps.")
        if record.get("stage") != "Pre-Ops" or record.get("sub_stage") != expected:
            raise HTTPException(409, f"{expected} is read-only because the case is currently at {record.get('stage')} · {record.get('sub_stage')}")
        if record.get("assignee_user_id") != user:
            raise HTTPException(403, "Only the assigned Pre-Ops officer can verify this step.")
        if record.get("status") in stage_move.CLOSED:
            raise HTTPException(423, "This case is closed and read-only.")
        state = get_state(record["id"])
        current_step_state = (state.get("step_state") or {}).get(expected)
        previously_completed = current_step_state == "Completed" or expected in (state.get("completed_steps") or [])
        if previously_completed and current_step_state not in {"In Progress", "Needs Redo", "Needs redo"}:
            # A returned case may keep the previous completion flag. Permit
            # repairs only when current registered readiness proves it incomplete;
            # otherwise the normal complete endpoint advances without modifying evidence.
            check = readiness_for(record, expected)
            if check.get("error") or check.get("ready") is not False:
                raise HTTPException(409, f"{expected} is already completed or readiness is unavailable. Continue through the current step after readiness is verified.")

    def save_kyc_result(record, user, key, result, verified_values=None):
        state = get_state(record["id"])
        values = dict(state.get("kyc_results") or {})
        values[key] = result
        with database("los").begin() as connection:
            sections = table("los", "application_sections")
            row = connection.execute(select(sections.c.payload).where(
                sections.c.application_id == record["id"], sections.c.section_code == "borrower").with_for_update()).first()
            if verified_values and result.get("status") == "VERIFIED" and row:
                borrower = merge_verified_borrower_values(row[0], key, verified_values)
                connection.execute(sections.update().where(
                    sections.c.application_id == record["id"], sections.c.section_code == "borrower"
                ).values(payload=borrower, updated_by=user, updated_at=now()))
        save_state(record, user, kyc=values)
        audit(user, record, "PREOPS_KYC_RESULT", new_value={"check": key, "status": result.get("status"), "reference": result.get("reference")})
        return result

    class ConsentInput(BaseModel):
        consented: bool
        purpose: str = Field(min_length=3, max_length=160)
        source: str = Field(default="CUSTOMER", pattern="^CUSTOMER$")
        consent_mode: str = Field(default="IN_PERSON", pattern="^(IN_PERSON|OTP|DIGITAL)$")

    class PanInput(BaseModel):
        pan: str = Field(pattern="^[A-Za-z]{5}[0-9]{4}[A-Za-z]$")
        name: str = Field(min_length=2, max_length=200)
        date_of_birth: str = Field(min_length=8, max_length=10)
        outcome: str | None = None

    class AadhaarInput(BaseModel):
        aadhaar_last_four: str = Field(pattern="^[0-9]{4}$")
        method: str = Field(default="OTP", pattern="^(OTP|OFFLINE)$")
        offline_document_id: int | None = None
        outcome: str | None = None

    class AddressInput(BaseModel):
        document_address: str = Field(min_length=5, max_length=500)

    class BankInput(BaseModel):
        beneficiary_name: str = Field(min_length=2, max_length=200)
        bank_name: str = Field(min_length=2, max_length=160)
        account_last_four: str = Field(pattern="^[0-9]{4}$")
        outcome: str | None = None

    class OverrideInput(BaseModel):
        check: str = Field(pattern="^(pan|aadhaar|address|bank_account)$")
        reason_code: str = Field(min_length=2, max_length=64)
        reason: str = Field(min_length=5, max_length=500)

    class ManualKycInput(BaseModel):
        check: str = Field(pattern="^(pan|aadhaar|address|bank_account)$")
        status: str = Field(pattern="^(VERIFIED|MISMATCH|FAILED)$")
        remarks: str = Field(min_length=5, max_length=500)

    class ScreeningInput(BaseModel):
        duplicate_override_reason_code: str | None = None
        duplicate_override_reason: str | None = None
        outcome: str | None = None

    class CompleteInput(BaseModel):
        remarks: str = Field(min_length=2, max_length=500)

    @router.get("/state")
    def state(branch: int, number: str, user: int = Depends(actor_dependency)):
        read_user(user, branch)
        record = case_loader(branch, number, user)
        value = get_state(record["id"])
        screening = dict(value.get("screening") or {})
        screening["negative_list_enabled"] = negative_list_is_enabled(record)
        providers = workflow_product_config(record).get("kyc_providers") or {}
        screening["kyc_providers"] = {key: providers.get(key, "mock") for key in ("pan", "aadhaar", "address", "bank_account")}
        configured_checks = workflow_product_config(record).get("verification_checks") or {}
        consent = dict(value.get("kyc_consent") or {})
        if consent.get("consented_by_user_id"):
            try:
                from app.modules.identity_org.public import employee_brief
                consent["consented_by_name"] = (employee_brief(user, branch, int(consent["consented_by_user_id"])) or {}).get("full_name")
            except (TypeError, ValueError, LookupError):
                consent["consented_by_name"] = None
        screening["verification_checks"] = {
            "KYC Verification": configured_checks.get("KYC Verification", ["pan", "aadhaar", "address", "bank_account"]),
            "Screening": configured_checks.get("Screening", ["dedupe", "bureau", "negative_list"]),
            "Query Clearance": configured_checks.get("Query Clearance", ["queries"]),
            "Bank Verification": configured_checks.get("Bank Verification", ["bank_account"]),
        }
        return {"kyc_consent": consent, "kyc_results": value.get("kyc_results") or {},
                "screening": screening, "kyc_providers": screening["kyc_providers"],
                "verification_checks": screening["verification_checks"],
                "completed_steps": value.get("completed_steps") or [], "step_state": value.get("step_state") or {}}

    @router.get("/readiness")
    def readiness(branch: int, number: str, step: str, user: int = Depends(actor_dependency)):
        read_user(user, branch)
        record = case_loader(branch, number, user)
        return readiness_for(record, step)

    @router.get("/reason-codes/{reason_type}")
    def preops_reason_codes(branch: int, number: str, reason_type: str, user: int = Depends(actor_dependency)):
        ops_user(user, branch)
        case_loader(branch, number, user)
        if reason_type not in {"DOCUMENT_REJECTION", "KYC_OVERRIDE", "DUPLICATE_OVERRIDE"}:
            raise HTTPException(404, "Unsupported Pre-Ops reason type")
        return list_reason_codes(reason_type, "Pre-Ops")

    @router.post("/kyc/consent")
    def record_consent(branch: int, number: str, data: ConsentInput, user: int = Depends(actor_dependency)):
        ops_user(user, branch)
        record = case_loader(branch, number, user)
        require_current_preops_step(record, "KYC Verification", user)
        if not data.consented:
            raise HTTPException(422, "Customer consent must be confirmed before starting KYC")
        previous = get_state(record["id"]).get("kyc_consent") or {}
        consent = {"source": data.source, "consented_by_user_id": user, "consented_at": now().isoformat(),
                   "purpose": data.purpose.strip(), "mode": data.consent_mode}
        save_state(record, user, consent=consent)
        audit(user, record, "PREOPS_KYC_CONSENT_RECORDED", old_value={"recorded": bool(previous)}, new_value={"recorded": True, "purpose": consent["purpose"], "mode": consent["mode"]})
        try:
            from app.modules.identity_org.public import employee_brief
            consent["consented_by_name"] = (employee_brief(user, branch, user) or {}).get("full_name") or f"Employee {user}"
        except Exception:
            consent["consented_by_name"] = f"Employee {user}"
        return consent

    @router.post("/kyc/pan")
    def pan_check(branch: int, number: str, data: PanInput, user: int = Depends(actor_dependency)):
        ops_user(user, branch); record = case_loader(branch, number, user); require_current_preops_step(record, "KYC Verification", user); require_consent(record); require_kyc_provider(record, "pan")
        outcome = data.outcome or selected_mock_outcome("pan", "success")
        result = verify_pan({"pan": data.pan.upper(), "name": data.name, "date_of_birth": data.date_of_birth,
                             "idempotency_key": f"{record['id']}:pan"}, outcome=outcome)
        sections = table("los", "application_sections")
        with database("los").connect() as connection:
            borrower = connection.execute(select(sections.c.payload).where(
                sections.c.application_id == record["id"], sections.c.section_code == "borrower")).scalar_one_or_none() or {}
        expected_name = str(borrower.get("full_name") or record.get("customer_name") or "").strip().casefold()
        expected_dob = str(borrower.get("date_of_birth") or borrower.get("dob") or "").strip()
        name_matches = bool(expected_name) and " ".join(data.name.split()).casefold() == " ".join(expected_name.split())
        normalized_dob = normalize_birth_date(data.date_of_birth)
        dob_matches = bool(normalized_dob) and normalized_dob == normalize_birth_date(expected_dob)
        result["name_match_score"] = 100 if name_matches and outcome == "success" else 62 if outcome == "mismatch" else 0
        result["dob_match"] = dob_matches and outcome == "success"
        if outcome == "success" and not (name_matches and dob_matches):
            result["status"] = "MISMATCH"
        result.pop("dob_match", None)
        result["dob_match"] = dob_matches and outcome == "success"
        return save_kyc_result(record, user, "pan", result, verified_values={
            "pan": data.pan.upper(), "full_name": data.name.strip(),
            "date_of_birth": normalized_dob or data.date_of_birth.strip()})

    @router.post("/kyc/aadhaar")
    def aadhaar_check(branch: int, number: str, data: AadhaarInput, user: int = Depends(actor_dependency)):
        ops_user(user, branch); record = case_loader(branch, number, user); require_current_preops_step(record, "KYC Verification", user); require_consent(record); require_kyc_provider(record, "aadhaar")
        if data.method == "OFFLINE":
            if data.offline_document_id is None:
                raise HTTPException(422, "KYC Verification tab · Select a verified Aadhaar document for offline KYC")
            documents = table("los", "application_documents")
            with database("los").connect() as connection:
                proof = connection.execute(select(documents.c.id).where(
                    documents.c.id == data.offline_document_id,
                    documents.c.application_id == record["id"],
                    func.lower(documents.c.category).in_(["aadhaar", "aadhar", "aadhaar_card", "aadhar_card"]),
                    documents.c.review_status == "VERIFIED")).first()
            if not proof:
                raise HTTPException(422, "KYC Verification tab · Offline KYC requires a verified Aadhaar document uploaded to this case")
        outcome = data.outcome or selected_mock_outcome("aadhaar", "success")
        result = verify_aadhaar({"aadhaar_last_four": data.aadhaar_last_four,
                                 "idempotency_key": f"{record['id']}:aadhaar:{data.method}"}, outcome=outcome, method=data.method)
        result["aadhaar_last_four"] = "XXXX" + result["aadhaar_last_four"][-4:]
        return save_kyc_result(record, user, "aadhaar", result, verified_values={"aadhaar_last_four": result["aadhaar_last_four"]})

    @router.post("/kyc/address")
    def address_check(branch: int, number: str, data: AddressInput, user: int = Depends(actor_dependency)):
        ops_user(user, branch); record = case_loader(branch, number, user); require_current_preops_step(record, "KYC Verification", user); require_consent(record); require_kyc_provider(record, "address")
        sections = table("los", "application_sections")
        requirements = table("los", "loan_requirement")
        with database("los").connect() as connection:
            borrower = connection.execute(select(sections.c.payload).where(
                sections.c.application_id == record["id"], sections.c.section_code == "borrower")).scalar_one_or_none() or {}
            product_fields = connection.execute(select(requirements.c.product_fields).where(
                requirements.c.application_id == record["id"])).scalar_one_or_none() or {}
        recorded = str(current_borrower_address(borrower) or product_fields.get("current_address") or "").strip().casefold()
        provided = data.document_address.strip().casefold()
        result = {"status": "VERIFIED" if recorded and recorded == provided else "MISMATCH",
                  "match_score": 100 if recorded and recorded == provided else 0,
                  "reference": "ADDR-" + hashlib.sha256(f"{record['id']}:{provided}".encode()).hexdigest()[:16].upper()}
        return save_kyc_result(record, user, "address", result, verified_values={
            "current_address": data.document_address.strip()})

    @router.post("/kyc/bank-account")
    def bank_check(branch: int, number: str, data: BankInput, user: int = Depends(actor_dependency)):
        ops_user(user, branch); record = case_loader(branch, number, user); require_current_preops_step(record, "KYC Verification", user); require_consent(record); require_kyc_provider(record, "bank_account")
        outcome = data.outcome or selected_mock_outcome("bank_account", "success")
        result = verify_bank_account({"beneficiary_name": data.beneficiary_name,
            "mock_account_name": "Mock Mismatch" if outcome == "mismatch" else data.beneficiary_name,
            "account_reference": f"{record['id']}:{data.account_last_four}", "bank_name": data.bank_name}, outcome=outcome)
        result.pop("account_name", None)
        return save_kyc_result(record, user, "bank_account", result, verified_values={
            "bank_name": data.bank_name.strip(), "account_last_four": data.account_last_four})

    @router.post("/kyc/override")
    def override_kyc(branch: int, number: str, data: OverrideInput, user: int = Depends(actor_dependency)):
        ops_user(user, branch); record = case_loader(branch, number, user); require_current_preops_step(record, "KYC Verification", user); require_consent(record)
        if not get_reason_code(data.reason_code.strip().upper(), "KYC_OVERRIDE", "Pre-Ops"):
            raise HTTPException(422, "Choose an active KYC override reason code from Masters")
        state_value = get_state(record["id"])
        values = dict(state_value.get("kyc_results") or {})
        values[data.check] = {"status": "OVERRIDDEN", "reason_code": data.reason_code.strip().upper(),
                              "reason": data.reason.strip(), "overridden_by": user, "overridden_at": now().isoformat()}
        save_state(record, user, kyc=values)
        audit(user, record, "PREOPS_KYC_MANUAL_OVERRIDE", new_value={"check": data.check, "reason_code": data.reason_code.strip().upper()}, reason=data.reason.strip())
        return values[data.check]

    @router.post("/kyc/manual")
    def manual_kyc(branch: int, number: str, data: ManualKycInput, user: int = Depends(actor_dependency)):
        ops_user(user, branch)
        record = case_loader(branch, number, user)
        require_current_preops_step(record, "KYC Verification", user)
        require_consent(record)
        previous = get_state(record["id"]).get("kyc_results") or {}
        result = merge_manual_kyc_result(previous.get(data.check), data.status, data.remarks, user, now().isoformat())
        save_kyc_result(record, user, data.check, result)
        audit(user, record, "PREOPS_KYC_MANUALLY_VERIFIED",
              old_value={"check": data.check, "status": (previous.get(data.check) or {}).get("status")},
              new_value={"check": data.check, "status": data.status, "verification_mode": "MANUAL"},
              reason=data.remarks.strip())
        return result

    @router.get("/screening/dedupe")
    def dedupe(branch: int, number: str, user: int = Depends(actor_dependency)):
        read_user(user, branch); record = case_loader(branch, number, user)
        requirements, cases, summary = (table("los", name) for name in ("loan_requirement", "application_details", "los_summary"))
        customers = table("customer", "customers")
        products = table("los", "product_versions")
        customer_ids = []
        customer_mobile = record.get("customer_mobile")
        with database("customer").connect() as connection:
            if customer_mobile:
                customer_ids = connection.execute(select(customers.c.id).where(customers.c.mobile == customer_mobile)).scalars().all()
        customer_join = cases.join(requirements, cases.c.id == requirements.c.application_id).join(products, requirements.c.product_version_id == products.c.id).join(summary, cases.c.id == summary.c.application_id)
        with database("los").connect() as connection:
            rows = connection.execute(select(cases.c.id, cases.c.application_number,
                cases.c.customer_id, summary.c.stage, summary.c.status, products.c.product_code).select_from(customer_join).where(
                cases.c.id != record["id"], cases.c.customer_id.in_(customer_ids),
                products.c.product_code == record.get("product_code")).limit(50)).mappings().all()
        with database("customer").connect() as connection:
            customer_rows = connection.execute(select(customers.c.id, customers.c.full_name, customers.c.mobile).where(
                customers.c.id.in_([row["customer_id"] for row in rows]))).mappings().all() if rows else []
        customer_map = {row["id"]: row for row in customer_rows}
        return {"checked": True, "matches": [{"id": row["id"], "application_number": row["application_number"],
            "borrower_name": customer_map.get(row["customer_id"], {}).get("full_name"),
            "mobile_masked": "***" + str(customer_map.get(row["customer_id"], {}).get("mobile", ""))[-4:],
            "stage": row["stage"], "status": row["status"]} for row in rows]}

    @router.post("/screening/run")
    def run_screening(branch: int, number: str, data: ScreeningInput, user: int = Depends(actor_dependency)):
        ops_user(user, branch); record = case_loader(branch, number, user); require_current_preops_step(record, "Screening (dedupe, bureau, CERSAI)", user); require_consent(record)
        state_value = get_state(record["id"]); current = dict(state_value.get("screening") or {})
        if current.get("bureau", {}).get("pulled_at"):
            raise HTTPException(409, "Bureau tab · A bureau report already exists within the current case reuse window")
        duplicate_data = dedupe(branch, number, user)
        if duplicate_data["matches"] and not (data.duplicate_override_reason_code and data.duplicate_override_reason):
            raise HTTPException(409, "Screening · Dedupe matches need an approved override reason before continuing")
        if duplicate_data["matches"] and not get_reason_code(data.duplicate_override_reason_code.upper(), "DUPLICATE_OVERRIDE", "Pre-Ops"):
            raise HTTPException(422, "Screening · Choose an active duplicate-override reason code from Masters")
        product_fields = record.get("product_fields") or {}
        sections = table("los", "application_sections")
        with database("los").connect() as connection:
            borrower = connection.execute(select(sections.c.payload).where(
                sections.c.application_id == record["id"], sections.c.section_code == "borrower")).scalar_one_or_none() or {}
        negative_list_enabled = negative_list_is_enabled(record)
        negative = check_negative_list({"pan": product_fields.get("pan_number") or borrower.get("pan_number") or borrower.get("pan"),
            "mobile": record.get("customer_mobile")}) if negative_list_enabled else {"matched": False, "matches": [], "skipped": True}
        outcome = data.outcome or selected_mock_outcome("credit_bureau", "pass")
        bureau = pull_credit_bureau({"application_id": record["id"], "idempotency_key": f"{record['id']}:bureau"}, outcome=outcome)
        policy_product = get_application_product(record["product_code"], record.get("sub_product_code") or "STANDARD")
        bureau_min_rule = (policy_product.get("policies") or {}).get("bureau_min_score") or {}
        minimum_value = bureau_min_rule.get("value")
        bureau_policy = "FAIL" if bureau.get("status") in {"FAILED", "TIMEOUT", "FAIL"} \
            or (minimum_value is not None and bureau.get("score") is not None and Decimal(str(bureau["score"])) < Decimal(str(minimum_value))) \
            else "REFER" if bureau.get("status") in {"REFER", "MISMATCH", "RETRY"} or minimum_value is None else "PASS"
        cersai_enabled = bool((record.get("configuration") or {}).get("cersai_enabled", False))
        cersai = check_cersai({"application_id": record["id"], "idempotency_key": f"{record['id']}:cersai"},
                               outcome=selected_mock_outcome("cersai", "success")) if cersai_enabled else {"status": "DISABLED"}
        screening = {"dedupe_checked": True, "dedupe_matches": duplicate_data["matches"],
            "dedupe_override_reason_code": data.duplicate_override_reason_code,
            "dedupe_override_reason": data.duplicate_override_reason, "negative_list_checked": True,
            "negative_list_enabled": negative_list_enabled,
            "negative_list_skipped": not negative_list_enabled,
            "negative_list_match": negative["matched"], "negative_list_matches": negative["matches"],
            "bureau": {key: value for key, value in bureau.items() if key != "raw_response"} | {
                "policy_decision": "FAIL" if negative["matched"] else bureau_policy,
                "rule_codes": ["NEGATIVE_LIST_HIT"] if negative["matched"] else [f"BUREAU_{bureau_policy}"],
            "policy_version": (policy_product.get("policy_versions") or {}).get("bureau_min_score"),
                "pulled_at": now().isoformat()}, "cersai_enabled": cersai_enabled,
            "cersai_status": cersai["status"]}
        raw = json.dumps(bureau.get("raw_response") or {}, sort_keys=True).encode()
        key = os.getenv("INTEGRATION_ADAPTER_ENCRYPTION_KEY") or os.getenv("MASTER_ENCRYPTION_KEY")
        if not key:
            raise HTTPException(503, "Screening cannot run: encrypted bureau storage is not configured. Set INTEGRATION_ADAPTER_ENCRYPTION_KEY in backend/.env and restart the API.")
        try:
            encrypted = Fernet(key.encode()).encrypt(raw).decode()
        except Exception as exc:
            raise HTTPException(503, "Screening cannot run: INTEGRATION_ADAPTER_ENCRYPTION_KEY in backend/.env is not a valid Fernet key.") from exc
        screening["bureau"]["raw_response_encrypted"] = encrypted
        screening["bureau"].pop("raw_response", None)
        save_state(record, user, screening=screening)
        audit(user, record, "PREOPS_SCREENING_COMPLETED", new_value={"decision": screening["bureau"]["policy_decision"],
            "rule_codes": screening["bureau"]["rule_codes"], "negative_list_match": negative["matched"]})
        return screening

    @router.get("/screening/bureau-raw")
    def bureau_raw(branch: int, number: str, user: int = Depends(actor_dependency)):
        read_user(user, branch); record = case_loader(branch, number, user)
        if not roles(user, branch).intersection({"PREOPS", "ADMIN", "SUPER_ADMIN", "CREDIT"}):
            raise HTTPException(403, "Pre-Ops, Credit, or Admin access is required")
        state_value = get_state(record["id"])
        encrypted = ((state_value.get("screening") or {}).get("bureau") or {}).get("raw_response_encrypted")
        if not encrypted:
            raise HTTPException(404, "No bureau raw response is stored")
        key = os.getenv("INTEGRATION_ADAPTER_ENCRYPTION_KEY") or os.getenv("MASTER_ENCRYPTION_KEY")
        if not key:
            raise HTTPException(503, "Encrypted bureau storage is not configured. Set INTEGRATION_ADAPTER_ENCRYPTION_KEY in backend/.env and restart the API.")
        return json.loads(Fernet(key.encode()).decrypt(encrypted.encode()))

    @router.post("/recheck")
    def recheck_pending_step(branch: int, number: str, step: str, user: int = Depends(actor_dependency)):
        """Reopen only a genuinely incomplete earlier mandatory step; not a stage move."""
        ops_user(user, branch)
        record = case_loader(branch, number, user)
        if record["stage"] != "Pre-Ops" or record.get("assignee_user_id") != user:
            raise HTTPException(403, "Only the current assigned Pre-Ops officer can recheck evidence.")
        master = table("los", "workflow_master")
        with database("los").begin() as connection:
            summary = table("los", "los_summary")
            current = lock_query_case(connection, summary, record["id"])
            stage_move.require_no_open_move(connection, record["id"])
            if current["stage"] != record["stage"] or current["sub_stage"] != record["sub_stage"] or current["assignee_user_id"] != user:
                raise HTTPException(409, "Case changed; refresh and retry.")
            configuration = connection.scalar(select(master.c.configuration).where(master.c.id == 1)) or {}
            flow = (configuration.get("products") or {}).get(record["product_code"]) or configuration
            stage = next((item for item in flow.get("stages", []) if item.get("label") == "Pre-Ops"), {})
            steps = [item["label"] for item in stage.get("steps", []) if item.get("label") and item.get("enabled", True)]
            if step not in steps or current["sub_stage"] not in steps or steps.index(step) >= steps.index(current["sub_stage"]):
                raise HTTPException(409, "Only an earlier step in this stage can be reopened.")
            check = readiness_for(record, step, connection)
            states = table("los", "preops_case_state")
            state = connection.execute(select(states).where(states.c.application_id == record["id"]).with_for_update()).mappings().one_or_none()
            if state is None:
                raise HTTPException(409, "No persisted evidence is available to recheck.")
            if check.get("ready") and step in (state.get("completed_steps") or []):
                raise HTTPException(409, "This mandatory item is already complete.")
            redo = set(steps[steps.index(step):])
            state_steps = dict(state.get("step_state") or {})
            state_steps.update({label: "Needs Redo" for label in redo})
            state_steps[step] = "In Progress"
            stamp = now()
            connection.execute(states.update().where(states.c.application_id == record["id"]).values(
                completed_steps=[label for label in state.get("completed_steps") or [] if label not in redo],
                step_state=state_steps, updated_by=user, updated_at=stamp))
            connection.execute(summary.update().where(summary.c.application_id == record["id"]).values(
                sub_stage=step, stage_entered_at=stamp))
            history = table("los", "stage_history")
            connection.execute(history.insert().values(application_id=record["id"], actor_id=user,
                from_stage="Pre-Ops", to_stage="Pre-Ops", from_sub_stage=current["sub_stage"], to_sub_stage=step,
                from_status=current["status"], to_status=current["status"], remarks="Recheck incomplete mandatory evidence",
                elapsed_seconds=max(0, int((stamp-current["stage_entered_at"]).total_seconds())), created_at=stamp))
        return {"stage": "Pre-Ops", "step": step}

    @router.post("/{step}/complete")
    def complete_step(branch: int, number: str, step: str, data: CompleteInput, user: int = Depends(actor_dependency)):
        ops_user(user, branch); record = case_loader(branch, number, user)
        if record.get("assignee_user_id") != user:
            raise HTTPException(403, "Only the assigned Pre-Ops officer can complete the step.")
        if record.get("stage_move_open"):
            raise HTTPException(409, "Complete Stage Move before normal verification steps.")
        if record.get("status") in stage_move.CLOSED:
            raise HTTPException(423, "This case is closed and read-only.")
        expected = {"document-scrutiny": "Document Scrutiny", "kyc-verification": "KYC Verification",
                    "screening-dedupe-bureau-cersai": "Screening (dedupe, bureau, CERSAI)", "query-clearance": "Query Clearance"}.get(step)
        if not expected or record["stage"] != "Pre-Ops" or record["sub_stage"] != expected:
            raise HTTPException(409, "This Pre-Ops step is not the current case step")
        check = readiness_for(record, expected)
        if check.get("error") or not check.get("ready"):
            raise HTTPException(409, {"message": f"{expected} is incomplete", "readiness": check})
        state_value = get_state(record["id"])
        done = [item for item in (state_value.get("completed_steps") or []) if item != expected]
        done.append(expected)
        preops_steps = dict(state_value.get("step_state") or {})
        preops_steps[expected] = "Completed"
        workflow = table("los", "workflow_master")
        with database("los").connect() as connection:
            workflow_config = connection.execute(select(workflow.c.configuration).where(workflow.c.id == 1)).scalar_one_or_none() or {}
        product_flow = (workflow_config.get("products") or {}).get(record["product_code"], {})
        stage = next((item for item in product_flow.get("stages", workflow_config.get("stages", [])) if item.get("label") == "Pre-Ops"), None)
        steps = [item.get("label") for item in (stage or {}).get("steps", []) if item.get("label")]
        if not steps:
            raise HTTPException(503, "Workflow master has no configured Pre-Ops steps")
        index = steps.index(expected)
        if index == len(steps) - 1:
            pending = []
            for configured_step in (stage or {}).get("steps", []):
                label = configured_step.get("label")
                if not label or not configured_step.get("enabled", True) or (configured_step.get("mandatory") is False or configured_step.get("required") is False):
                    continue
                current_check = readiness_for(record, label)
                pending.extend({**item, "step": label, "eligible_role": "PREOPS"}
                    for item in current_check.get("items", []) if not item.get("done"))
                if current_check.get("error") or label not in done:
                    pending.append({"label": current_check.get("error") or f"Complete {label}", "step": label, "eligible_role": "PREOPS"})
            if pending:
                raise HTTPException(409, {"message": "Mandatory Pre-Ops completion checks are pending", "pending_items": pending})
        if index + 1 < len(steps):
            summary = table("los", "los_summary"); histories = table("los", "stage_history")
            queries = table("los", "application_queries")
            stamp = now()
            with database("los").begin() as connection:
                locked = lock_query_case(connection, summary, record["id"])
                if locked["assignee_user_id"] != user or locked["sub_stage"] != expected or locked["stage"] != "Pre-Ops":
                    raise HTTPException(409, "Case assignment or step changed; refresh and retry.")
                stage_move.require_no_open_move(connection, record["id"])
                require_no_blocking_queries(connection, queries, record["id"])
                check_locked = readiness_for(record, expected, connection)
                if not check_locked.get("ready") or check_locked.get("error"):
                    raise HTTPException(409, {"message": f"{expected} is incomplete", "readiness": check_locked})
                states = table("los", "preops_case_state")
                actual_state = get_state(record["id"], connection)
                if (actual_state.get("completed_steps") or []) != (state_value.get("completed_steps") or []):
                    raise HTTPException(409, "Pre-Ops completion changed. Refresh before submitting.")
                values = dict(completed_steps=done, step_state=preops_steps, updated_by=user, updated_at=stamp)
                if connection.scalar(select(states.c.application_id).where(states.c.application_id == record["id"])):
                    connection.execute(states.update().where(states.c.application_id == record["id"]).values(**values))
                else:
                    connection.execute(states.insert().values(application_id=record["id"], **values))
                paused_seconds = connection.scalar(select(func.coalesce(func.sum(queries.c.tat_pause_seconds), 0)).where(
                    queries.c.application_id == record["id"], queries.c.created_at >= record["stage_entered_at"])) or 0
                elapsed_seconds = max(0, int((stamp - record["stage_entered_at"]).total_seconds()) - int(paused_seconds))
                result = connection.execute(summary.update().where(summary.c.application_id == record["id"],
                    summary.c.stage == "Pre-Ops", summary.c.sub_stage == expected).values(
                    sub_stage=steps[index + 1], status="Submitted", stage_entered_at=stamp))
                if result.rowcount != 1:
                    raise HTTPException(409, "Case step changed; reload and retry")
                connection.execute(histories.insert().values(application_id=record["id"], actor_id=user,
                    from_stage="Pre-Ops", to_stage="Pre-Ops", from_sub_stage=expected, to_sub_stage=steps[index + 1],
                    from_status=record["status"], to_status="Submitted", remarks=data.remarks.strip(), elapsed_seconds=elapsed_seconds, created_at=stamp))
            audit(user, record, "PREOPS_STEP_COMPLETED", old_value={"step": expected}, new_value={"step": steps[index + 1]})
            return {"stage": "Pre-Ops", "step": steps[index + 1], "status": "Submitted"}
        # Resolve the actual configured Credit path before completion. A modern
        # referral needs a submitted CAM and a server-bound BUREAU deviation.
        screening = dict(state_value.get("screening") or {})
        policy_decision = (screening.get("bureau") or {}).get("policy_decision")
        credit = next((item for item in product_flow.get("stages", workflow_config.get("stages", []))
                       if item.get("label") == "Credit"), None)
        credit_steps = [item.get("label") for item in (credit or {}).get("steps", [])]
        target_step = workflow_substage("Credit")
        if policy_decision not in {"PASS", "REFER", "FAIL"}:
            raise HTTPException(409, "Complete Screening and record its decision before Query Clearance.")
        if "CAM (Credit Appraisal Memo)" in credit_steps:
            if policy_decision == "FAIL":
                raise HTTPException(409, "Screening FAIL is held in Pre-Ops. An authorized Credit policy decision is required; "
                    "the application has not been rejected or advanced.")
            target_step = "CAM (Credit Appraisal Memo)"
            if policy_decision == "REFER":
                if "Deviations" not in credit_steps:
                    raise HTTPException(409, "The configured Credit workflow requires CAM and Deviations for a referral.")
                screening["credit_handoff"] = "CAM_REFERRAL"
            else:
                screening.pop("credit_handoff", None)
        elif policy_decision in {"REFER", "FAIL"}:
            if "Deviation Review" not in credit_steps:
                raise HTTPException(409, "Screening requires Credit review but no configured referral route is available.")
            target_step = "Deviation Review"

        def record_clearance(connection):
            # The same transaction moves the stage and records the referral,
            # so a rejected transition never leaves a completed clearance.
            current_case = lock_query_case(connection, table("los", "los_summary"), record["id"])
            if current_case["stage"] != "Pre-Ops" or current_case["sub_stage"] != expected or current_case["assignee_user_id"] != user:
                raise HTTPException(409, "Case step changed; refresh before completing Query Clearance.")
            require_no_blocking_queries(connection, table("los", "application_queries"), record["id"])
            states = table("los", "preops_case_state")
            current = connection.execute(select(states).where(
                states.c.application_id == record["id"]).with_for_update()).mappings().one_or_none()
            if not current or (current.get("screening") or {}) != (state_value.get("screening") or {}) or (
                current.get("completed_steps") or []) != (state_value.get("completed_steps") or []):
                raise HTTPException(409, "Pre-Ops evidence changed; refresh the case before completing Query Clearance.")
            for configured_step in (stage or {}).get("steps", []):
                label = configured_step.get("label")
                if not label or not configured_step.get("enabled", True) or configured_step.get("mandatory") is False or configured_step.get("required") is False:
                    continue
                live_check = readiness_for(record, label, connection)
                if not live_check.get("ready") or live_check.get("error") or label not in done:
                    raise HTTPException(409, {"message": f"{label} is incomplete", "readiness": live_check})
            connection.execute(states.update().where(states.c.application_id == record["id"]).values(
                completed_steps=done, step_state=preops_steps, screening=screening, updated_by=user, updated_at=now()))

        move_case(record, user, "Pre-Ops", record["status"], "Credit", target_step, "Pending Review",
                  data.remarks.strip(), write_extra=record_clearance)
        return {"stage": "Credit", "step": target_step, "status": "Pending Review"}

    return router
