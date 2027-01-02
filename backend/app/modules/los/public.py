"""Stable LOS interface for event consumers and other modules."""
from app.modules.los.services.branch_reference_service import handle_branch_changed_v1
from app.modules.los.services.nominee import downstream_nominee


def create_application_stage_router(actor_dependency):
    from app.modules.los.api.application_stage import (
        create_application_stage_router as build,
    )
    return build(actor_dependency)


def create_credit_workflow_router(actor_dependency):
    from app.modules.los.api.credit_workflow import (
        create_credit_workflow_router as build,
    )
    return build(actor_dependency)


def create_allocation_router(actor_dependency):
    from app.modules.los.api.allocation import create_allocation_router as build
    return build(actor_dependency)


def create_post_sanction_router(actor_dependency):
    from app.modules.los.api.post_sanction_workflow import (
        create_post_sanction_router as build,
    )
    return build(actor_dependency)


def subscribe_loan_number_consumer():
    from app.modules.los.services.loan_number_service import handle_credit_approved_v1
    from app.shared.events.bus import event_bus
    from app.shared.events.contracts import CREDIT_APPROVED, CREDIT_APPROVED_VERSION
    event_bus.subscribe(CREDIT_APPROVED, CREDIT_APPROVED_VERSION, handle_credit_approved_v1)


def current_revision_time(application_id):
    from app.modules.los.services.case_data_rework import (
        current_revision_time as lookup,
    )
    return lookup(application_id)


def current_revision(application_id):
    from app.modules.los.services.case_data_rework import current_revision as lookup
    return lookup(application_id)


def get_loan_number(application_id: int):
    """Return the immutable loan number for a case, or None before approval."""
    from app.modules.los.services.loan_number_service import get_loan_number as lookup
    return lookup(application_id)


def _document_borrower_values(borrower, kyc_results):
    """Normalize saved borrower fields and expose them as verified only after Pre-Ops checks."""
    from app.modules.los.services.borrower_identity import current_borrower_address

    borrower = dict(borrower or {})
    verified = borrower.get("kyc_verified") or {}
    full_name = borrower.get("full_name") or borrower.get("name")
    pan = borrower.get("pan") or borrower.get("pan_number") or verified.get("pan")
    address = (current_borrower_address(borrower) or verified.get("current_address") or
               verified.get("address"))
    normalized = borrower | {"full_name": full_name, "pan": pan, "current_address": address}
    # Older cases and KYC payloads use the longer names; keep the document
    # keys consistent without replacing a saved nonempty value.
    for short, long in (("mobile", "mobile_number"), ("email", "email_address")):
        value = borrower.get(short) or borrower.get(long)
        normalized[short] = borrower.get(short) or value
        normalized[long] = borrower.get(long) or value
    results = kyc_results or {}
    kyc = {
        "full_name": full_name if (results.get("pan") or {}).get("status") == "VERIFIED" else None,
        "pan": pan if (results.get("pan") or {}).get("status") == "VERIFIED" else None,
        "current_address": address if (results.get("address") or {}).get("status") == "VERIFIED" else None,
    }
    return normalized, kyc


def _document_company_values(product):
    """Only public legal identity from the effective policy; no sample defaults."""
    profile = (product.get("policies") or {}).get("company_profile") or {}
    if not isinstance(profile, dict):
        return {}
    allowed = ("legal_name", "registered_office", "city", "state", "postal_code",
               "cin", "gstin", "website", "customer_service_email", "customer_service_phone")
    return {key: profile[key].strip() for key in allowed
            if isinstance(profile.get(key), str) and profile[key].strip()}


def _document_credit_terms(approved_amount, approved_tenure, approved_rate):
    """Parse approved terms defensively; incomplete sanction data is a validation issue, not a 500."""
    from decimal import Decimal, InvalidOperation

    def decimal_value(value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        try:
            parsed = Decimal(str(value).strip())
        except (InvalidOperation, TypeError, ValueError):
            return None
        return parsed if parsed.is_finite() else None

    amount = decimal_value(approved_amount)
    rate = decimal_value(approved_rate)
    try:
        tenure = int(approved_tenure) if approved_tenure is not None and str(approved_tenure).strip() else None
    except (TypeError, ValueError, OverflowError):
        tenure = None
    if tenure is not None and tenure <= 0:
        tenure = None
    return amount, tenure, rate


def load_document_context(application_id, user_id):
    """Build document inputs from saved case, approved decision and locked sanction snapshot."""
    from decimal import Decimal

    from sqlalchemy import select

    from app.modules.identity_org.public import los_branch_access, los_role_codes
    from app.modules.insurance.public import (
        elected_plan_document_fields,
        get_application_election,
    )
    from app.modules.los.services.agreement_prefill import (
        agreement_prefill,
        amount_in_words,
        document_date,
        scheduled_interest,
    )
    from app.modules.los.services.post_sanction_rules import sanction_fee_is_locked
    from app.modules.product_policy.public import (
        calculate_schedule,
        get_application_product,
    )
    from app.shared.db import database, table

    apps, reqs, summary, products = (table("los", name) for name in (
        "application_details", "loan_requirement", "los_summary", "product_versions"))
    stmt = select(apps, reqs, summary, apps.c.created_at.label("application_created_at"), products.c.product_code, products.c.sub_product_code,
        products.c.product_name, products.c.configuration.label("product_configuration")).select_from(
        apps.join(reqs, reqs.c.application_id == apps.c.id).join(summary, summary.c.application_id == apps.c.id)
        .join(products, products.c.id == reqs.c.product_version_id)).where(apps.c.id == application_id)
    with database("los").connect() as conn:
        row = conn.execute(stmt).mappings().one_or_none()
    if not row: raise LookupError("Application not found")
    record = dict(row)
    if user_id is not None:
        role_set = los_role_codes(user_id, record["branch_id"])
        if not role_set.intersection({"ADMIN", "SUPER_ADMIN"}): los_branch_access(user_id, record["branch_id"])
        from app.modules.los.services.stage_move import require_case_visibility
        with database("los").connect() as conn:
            require_case_visibility(user_id, record, conn, roles=role_set)
    sections = table("los", "application_sections")
    decisions = table("los", "credit_decisions")
    state_table = table("los", "post_sanction_workflow_state")
    with database("los").connect() as conn:
        borrower = conn.execute(select(sections.c.payload).where(sections.c.application_id == application_id,
            sections.c.section_code == "borrower")).scalar_one_or_none() or {}
        communication = conn.execute(select(sections.c.payload).where(sections.c.application_id == application_id,
            sections.c.section_code == "communication")).scalar_one_or_none() or {}
        guarantor = conn.execute(select(sections.c.payload).where(sections.c.application_id == application_id,
            sections.c.section_code == "guarantor")).scalar_one_or_none() or {}
        co_borrower = conn.execute(select(sections.c.payload).where(sections.c.application_id == application_id,
            sections.c.section_code == "co_borrower")).scalar_one_or_none() or {}
        parties_payload = conn.execute(select(sections.c.payload).where(sections.c.application_id == application_id,
            sections.c.section_code == "co_applicants_guarantors")).scalar_one_or_none() or {}
        decision = conn.execute(select(decisions).where(decisions.c.application_id == application_id,
            decisions.c.decision_type == "FINAL_CREDIT_APPROVAL", decisions.c.decision == "APPROVE",
            decisions.c.status == "APPROVED").order_by(decisions.c.version.desc()).limit(1)).mappings().one_or_none()
        state = conn.execute(select(state_table).where(state_table.c.application_id == application_id)).mappings().one_or_none()
    state = dict(state) if state else {}
    sanction = state.get("sanction") or {}
    product_fields = record.get("product_fields") or {}
    fee = state.get("fee_breakup") or product_fields.get("sanction_fee_breakup") or {}
    approved_payload = dict(decision["payload"] or {}) if decision else {}
    approved_amount = approved_payload.get("approved_amount") or sanction.get("amount")
    approved_tenure = approved_payload.get("approved_tenure_months") or sanction.get("tenure_months")
    approved_rate = approved_payload.get("annual_rate_pct") or sanction.get("annual_interest_rate")
    amount, tenure, rate = _document_credit_terms(approved_amount, approved_tenure, approved_rate)
    product = get_application_product(record["product_code"], record.get("sub_product_code") or "STANDARD")
    schedule = {}
    if amount is not None and tenure is not None and rate is not None:
        fee_input = {"application_id": application_id, "product_code": record["product_code"],
            "sub_product_code": record.get("sub_product_code") or "STANDARD", "requested_amount": str(amount),
            "sanctioned_amount": str(amount), "tenure_months": tenure, "annual_interest_rate": str(rate),
            "selected_options": (record.get("product_fields") or {}).get("selected_fee_options", []),
            "actuals": (record.get("product_fields") or {}).get("fee_actuals", {})}
        schedule = calculate_schedule(amount, rate, tenure, application=fee_input, record=False)
        schedule["amount"] = str(amount)
        schedule["tenure_months"] = tenure
        schedule["total_repayment"] = str(sum((Decimal(str(row["payment"])) for row in schedule.get("schedule", [])), Decimal("0")))
    preops_state_table = table("los", "preops_case_state")
    with database("los").connect() as conn:
        preops_state = conn.execute(select(preops_state_table).where(
            preops_state_table.c.application_id == application_id)).mappings().one_or_none()
    preops_state = dict(preops_state) if preops_state else {}
    borrower, kyc = _document_borrower_values(borrower, preops_state.get("kyc_results") or {})
    borrower_age = None
    dob = kyc.get("date_of_birth") or borrower.get("date_of_birth")
    if dob:
        from datetime import date
        try:
            born = date.fromisoformat(str(dob)[:10]); today = date.today()
            borrower_age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        except ValueError: borrower_age = None
    execution_state = kyc.get("state") or kyc.get("state_code") or borrower.get("execution_state")
    from app.modules.los.services.nominee import (
        application_nominee_payload,
        application_parties,
    )
    parties = application_parties(parties_payload)
    guarantors = [person for person in parties if person["party_type"] == "GUARANTOR"]
    co_applicants = [person for person in parties if person["party_type"] == "CO_APPLICANT"]
    application_nominee = application_nominee_payload(communication)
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
    current_insurance_nominee = downstream_nominee(application_nominee,
        election.get("nominee_json") if election else None)
    from app.modules.los.services.loan_number_service import get_loan_number
    loan_number = get_loan_number(application_id)
    customers = table("customer", "customers")
    with database("customer").connect() as conn:
        customer_number = conn.scalar(select(customers.c.customer_code).where(customers.c.id == record["customer_id"]))
    borrower["customer_number"] = customer_number
    insurance_values = {"election": election.get("election") if election else None,
        "election_status": election.get("status") if election else None,
        "premium_total": str(election.get("premium_total")) if election and election.get("premium_total") is not None else None,
        "sum_assured": str(election.get("sum_assured")) if election and election.get("sum_assured") is not None else None,
        "cover_term_months": election.get("cover_term_months") if election else None,
        "nominee": current_insurance_nominee,
        **elected_plan_document_fields(election, record["product_code"])}
    validity_days = None
    if sanction.get("valid_until") and sanction.get("approved_at"):
        from datetime import date, datetime
        try:
            approved_on = datetime.fromisoformat(str(sanction["approved_at"]).replace("Z", "+00:00")).date()
            validity_days = (date.fromisoformat(str(sanction["valid_until"])[:10]) - approved_on).days
        except (TypeError, ValueError):
            validity_days = None
    values = {"application": {"application_number": record.get("application_number"), "id": application_id,
        "loan_account_number": loan_number, "customer_id": customer_number, "customer_number": customer_number,
        "execution_state": execution_state, "purpose": record.get("purpose"),
        "created_date": document_date(record.get("application_created_at"))}, "insurance": insurance_values,
        "company": _document_company_values(product),
        "nominee": application_nominee,
        "borrower": borrower, "credit": {"sanction_validity_days": validity_days,
          "sanction_approved_date": document_date(sanction.get("approved_at")) if sanction.get("approved_by") else None},
        "co_borrower": dict(co_borrower) if co_borrower else None,
        "guarantor": dict(guarantor) if guarantor else None, "approved_credit": {
            "amount": approved_amount, "tenure_months": approved_tenure,
            "amount_in_words": amount_in_words(approved_amount),
            "annual_interest_rate": approved_rate, "emi": schedule.get("emi")},
        "fee_breakup": fee, "schedule": dict(schedule, total_interest=scheduled_interest(schedule, approved_amount)), "branch": {"name": record.get("branch_name")},
        "product": {"name": record.get("product_name")}}
    fee_locked = sanction_fee_is_locked(fee, sanction, product_fields)
    values["agreement"] = agreement_prefill(
        borrower=borrower, parties_payload=parties_payload, co_borrower=co_borrower,
        guarantor=guarantor, product_configuration=product_configuration, fee=fee,
        fee_locked=fee_locked, insurance=insurance_values,
    )
    source_hashes = {"case_data_revision": current_revision(application_id),"application": str(record.get("updated_at") or ""), "credit_decision": str(decision["id"] if decision else ""),
        "fee_snapshot": str(fee.get("total_fees", "")), "schedule_apr": str(schedule.get("apr_pct", ""))}
    context = {"case_stage": record.get("stage"), "case_sub_stage": record.get("sub_stage"),
        "application": {"id": application_id, "application_number": record.get("application_number"), **{key: borrower.get(key) for key in ("full_name", "pan", "current_address")}},
        "approved_credit": {"amount": approved_amount, "tenure_months": approved_tenure,
            "annual_interest_rate": approved_rate, "emi": schedule.get("emi")},
        "locked_fee_breakup": fee, "approved_fee_breakup": product_fields.get("sanction_fee_breakup") or fee,
        "fee_breakup_locked": fee_locked,
        "schedule": schedule, "kyc": kyc, "product": product, "product_code": record["product_code"],
        "sub_product_code": record.get("sub_product_code") or "STANDARD",
        "execution_state": execution_state, "borrower_age": borrower_age,
        "approved_deviation": bool(approved_payload.get("approved_deviation")),
        "application_nominee": application_nominee,
        "guarantor_required": bool(product_configuration.get("guarantor_required")),
        "co_borrower_required": bool(product_configuration.get("co_borrower_required")),
        "co_borrower": dict(co_borrower) if co_borrower else None,
        "guarantor": dict(guarantor) if guarantor else None, "insurance_offered": bool(product_configuration.get("credit_life_offered")),
        "insurance_election": election.get("election") if election else None,
        "insurance_election_id": election.get("id") if election else None, "source_hashes": source_hashes,
        "template_values": values, "loan_number": loan_number, "signers": signers,
        "guarantors": guarantors, "co_applicants": co_applicants,
        "integration_mock": product_configuration.get("integration_mock", {}),
        "_diagnostic_source_data": {"sanction": sanction, "step_state": state.get("step_state") or {},
            "kyc_results": preops_state.get("kyc_results") or {},
            "credit_decision_status": decision.get("status") if decision else None,
            "approved_credit_payload": approved_payload,
            "product_fields": product_fields, "fee_breakup": fee, "borrower": borrower}}
    return context


__all__ = [
    "create_allocation_router",
    "create_application_stage_router",
    "create_credit_workflow_router",
    "create_post_sanction_router",
    "current_revision",
    "current_revision_time",
    "downstream_nominee",
    "get_loan_number",
    "handle_branch_changed_v1",
    "load_document_context",
    "open_branch_employee_cases",
    "subscribe_loan_number_consumer",
]


def open_branch_employee_cases(employee_id: int, branch_id: int):
    """Read original-branch work that must be reassigned before removing sales access."""
    from sqlalchemy import or_, select

    from app.shared.db import database, table
    cases, summary, assignments, intake = (table("los", key) for key in
        ("application_details", "los_summary", "allocation_assignments", "application_stage_cases"))
    terminal = ("Completed", "Rejected", "Cancelled", "Declined", "Disbursed")
    open_assignment = select(assignments.c.id).where(assignments.c.application_id == cases.c.id,
        assignments.c.status == "OPEN", assignments.c.assigned_user_id == employee_id).exists()
    with database("los").connect() as connection:
        numbers = connection.execute(select(cases.c.application_number).select_from(
            cases.join(summary, summary.c.application_id == cases.c.id)).where(
                cases.c.branch_id == branch_id, summary.c.status.notin_(terminal),
                or_(summary.c.assignee_user_id == employee_id, open_assignment,
                    (summary.c.stage == "Application") & (cases.c.sourced_by_user_id == employee_id)))).scalars().all()
        leads = connection.execute(select(intake.c.lead_number).where(
            intake.c.branch_id == branch_id, intake.c.sourcing_employee_id == employee_id,
            intake.c.deleted_at.is_(None), intake.c.status.notin_(terminal), intake.c.application_number.is_(None))).scalars().all()
    return sorted(set(numbers + leads))
