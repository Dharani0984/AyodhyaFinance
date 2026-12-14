"""Stable LOS interface for event consumers and other modules."""
from app.modules.los.services.branch_reference_service import handle_branch_changed_v1

def create_application_stage_router(actor_dependency):
    from app.modules.los.api.application_stage import create_application_stage_router as build
    return build(actor_dependency)


def create_credit_workflow_router(actor_dependency):
    from app.modules.los.api.credit_workflow import create_credit_workflow_router as build
    return build(actor_dependency)


def create_allocation_router(actor_dependency):
    from app.modules.los.api.allocation import create_allocation_router as build
    return build(actor_dependency)


def create_post_sanction_router(actor_dependency):
    from app.modules.los.api.post_sanction_workflow import create_post_sanction_router as build
    return build(actor_dependency)


def subscribe_loan_number_consumer():
    from app.shared.events.bus import event_bus
    from app.shared.events.contracts import CREDIT_APPROVED, CREDIT_APPROVED_VERSION
    from app.modules.los.services.loan_number_service import handle_credit_approved_v1
    event_bus.subscribe(CREDIT_APPROVED, CREDIT_APPROVED_VERSION, handle_credit_approved_v1)


def get_loan_number(application_id: int):
    """Return the immutable loan number for a case, or None before approval."""
    from app.modules.los.services.loan_number_service import get_loan_number as lookup
    return lookup(application_id)


def load_document_context(application_id, user_id):
    """Build document inputs from saved case, approved decision and locked sanction snapshot."""
    from decimal import Decimal
    from sqlalchemy import select
    from app.shared.db import database, table
    from app.modules.identity_org.public import branch_access, role_codes
    from app.modules.product_policy.public import calculate_schedule, get_application_product
    from app.modules.insurance.public import get_application_election

    apps, reqs, summary, products = (table("los", name) for name in (
        "application_details", "loan_requirement", "los_summary", "product_versions"))
    stmt = select(apps, reqs, summary, products.c.product_code, products.c.sub_product_code,
        products.c.product_name, products.c.configuration.label("product_configuration")).select_from(
        apps.join(reqs, reqs.c.application_id == apps.c.id).join(summary, summary.c.application_id == apps.c.id)
        .join(products, products.c.id == reqs.c.product_version_id)).where(apps.c.id == application_id)
    with database("los").connect() as conn:
        row = conn.execute(stmt).mappings().one_or_none()
    if not row: raise LookupError("Application not found")
    record = dict(row)
    role_set = role_codes(user_id, record["branch_id"]) | role_codes(user_id)
    if not role_set.intersection({"ADMIN", "SUPER_ADMIN"}): branch_access(user_id, record["branch_id"])
    sections = table("los", "application_sections")
    decisions = table("los", "credit_decisions")
    state_table = table("los", "post_sanction_workflow_state")
    with database("los").connect() as conn:
        borrower = conn.execute(select(sections.c.payload).where(sections.c.application_id == application_id,
            sections.c.section_code == "borrower")).scalar_one_or_none() or {}
        guarantor = conn.execute(select(sections.c.payload).where(sections.c.application_id == application_id,
            sections.c.section_code == "guarantor")).scalar_one_or_none() or {}
        co_borrower = conn.execute(select(sections.c.payload).where(sections.c.application_id == application_id,
            sections.c.section_code == "co_borrower")).scalar_one_or_none() or {}
        decision = conn.execute(select(decisions).where(decisions.c.application_id == application_id,
            decisions.c.decision_type == "FINAL_CREDIT_APPROVAL", decisions.c.decision == "APPROVE",
            decisions.c.status == "APPROVED").order_by(decisions.c.version.desc()).limit(1)).mappings().one_or_none()
        state = conn.execute(select(state_table).where(state_table.c.application_id == application_id)).mappings().one_or_none()
    state = dict(state) if state else {}
    sanction = state.get("sanction") or {}
    fee = state.get("fee_breakup") or {}
    approved_payload = dict(decision["payload"] or {}) if decision else {}
    try:
        amount = Decimal(str(sanction.get("amount") or approved_payload["approved_amount"]))
        tenure = int(sanction.get("tenure_months") or approved_payload["approved_tenure_months"])
        rate = Decimal(str(sanction.get("annual_interest_rate") or approved_payload["annual_rate_pct"]))
    except (KeyError, TypeError, ValueError):
        amount, tenure, rate = None, None, None
    product = get_application_product(record["product_code"], record.get("sub_product_code") or "STANDARD")
    schedule = {}
    if amount is not None:
        fee_input = {"application_id": application_id, "product_code": record["product_code"],
            "sub_product_code": record.get("sub_product_code") or "STANDARD", "requested_amount": str(amount),
            "sanctioned_amount": str(amount), "tenure_months": tenure, "annual_interest_rate": str(rate),
            "selected_options": (record.get("product_fields") or {}).get("selected_fee_options", []),
            "actuals": (record.get("product_fields") or {}).get("fee_actuals", {})}
        schedule = calculate_schedule(amount, rate, tenure, application=fee_input)
        schedule["amount"] = str(amount)
        schedule["tenure_months"] = tenure
        schedule["total_repayment"] = str(sum((Decimal(str(row["payment"])) for row in schedule.get("schedule", [])), Decimal("0")))
    borrower = dict(borrower)
    kyc = borrower.get("kyc_verified") or {}
    borrower_age = None
    dob = kyc.get("date_of_birth") or borrower.get("date_of_birth")
    if dob:
        from datetime import date
        try:
            born = date.fromisoformat(str(dob)[:10]); today = date.today()
            borrower_age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        except ValueError: borrower_age = None
    execution_state = kyc.get("state") or kyc.get("state_code") or borrower.get("execution_state")
    product_configuration = record.get("product_configuration") or {}
    company_signatory = product_configuration.get("company_authorized_signatory") or {}
    signers = []
    for signer_role, person in (("borrower", borrower), ("co_borrower", dict(co_borrower)), ("guarantor", dict(guarantor))):
        if not person: continue
        full_name = person.get("full_name") or person.get("name")
        if full_name:
            signers.append({"role": signer_role, "name": full_name,
                "mobile": person.get("mobile_number") or person.get("mobile"),
                "email": person.get("email_address") or person.get("email"), "method": "AADHAAR_OTP"})
    if company_signatory.get("name"):
        signers.append({"role": "company", "name": company_signatory["name"],
            "mobile": company_signatory.get("mobile"), "email": company_signatory.get("email"),
            "method": company_signatory.get("method")})
    election = get_application_election(application_id)
    from app.modules.los.services.loan_number_service import get_loan_number
    loan_number = get_loan_number(application_id)
    insurance_values = {"election": election.get("election") if election else None,
        "election_status": election.get("status") if election else None,
        "premium_total": str(election.get("premium_total")) if election and election.get("premium_total") is not None else None,
        "sum_assured": str(election.get("sum_assured")) if election and election.get("sum_assured") is not None else None,
        "cover_term_months": election.get("cover_term_months") if election else None,
        "nominee": election.get("nominee_json") if election else None}
    values = {"application": {"application_number": record.get("application_number"), "id": application_id,
        "loan_account_number": loan_number, "execution_state": execution_state}, "insurance": insurance_values,
        "borrower": borrower, "co_borrower": dict(co_borrower) if co_borrower else None,
        "guarantor": dict(guarantor) if guarantor else None, "approved_credit": {
            "amount": approved_payload.get("approved_amount"), "tenure_months": approved_payload.get("approved_tenure_months"),
            "annual_interest_rate": approved_payload.get("annual_rate_pct"), "emi": schedule.get("emi")},
        "fee_breakup": fee, "schedule": schedule, "branch": {"name": record.get("branch_name")},
        "product": {"name": record.get("product_name")}}
    source_hashes = {"application": str(record.get("updated_at") or ""), "credit_decision": str(decision["id"] if decision else ""),
        "fee_snapshot": str(fee.get("total_fees", "")), "schedule_apr": str(schedule.get("apr_pct", ""))}
    context = {"case_stage": record.get("stage"), "case_sub_stage": record.get("sub_stage"),
        "application": {"application_number": record.get("application_number"), **{key: borrower.get(key) for key in ("full_name", "pan", "current_address")}},
        "approved_credit": {"amount": approved_payload.get("approved_amount"), "tenure_months": approved_payload.get("approved_tenure_months"),
            "annual_interest_rate": approved_payload.get("annual_rate_pct"), "emi": schedule.get("emi")},
        "locked_fee_breakup": fee, "approved_fee_breakup": (record.get("product_fields") or {}).get("sanction_fee_breakup") or fee,
        "fee_breakup_locked": bool(fee and (record.get("product_fields") or {}).get("sanction_fee_breakup")),
        "schedule": schedule, "kyc": kyc, "product": product, "product_code": record["product_code"],
        "execution_state": execution_state, "borrower_age": borrower_age,
        "approved_deviation": bool(approved_payload.get("approved_deviation")),
        "guarantor_required": bool(product_configuration.get("guarantor_required")),
        "co_borrower_required": bool(product_configuration.get("co_borrower_required")),
        "guarantor": dict(guarantor) if guarantor else None, "insurance_offered": bool(product_configuration.get("credit_life_offered")),
        "insurance_election": election.get("election") if election else None, "source_hashes": source_hashes,
        "template_values": values, "loan_number": loan_number, "signers": signers,
        "integration_mock": product_configuration.get("integration_mock", {})}
    return context


__all__ = ["create_application_stage_router", "create_credit_workflow_router", "create_allocation_router",
           "create_post_sanction_router", "handle_branch_changed_v1", "load_document_context",
           "get_loan_number", "subscribe_loan_number_consumer"]
