"""Development/test-only diagnostics for document-pack readiness and provenance."""
from __future__ import annotations

from collections.abc import Mapping

from .document_service import PLACEHOLDER, REPAYMENT_TABLE_KEY, template_value


def _present(value):
    return value is not None and not (isinstance(value, str) and not value.strip())


_KNOWN_SOURCES = {
    "application.created_date": ("los.application_details", "created_at displayed in IST"),
    "credit.sanction_approved_date": ("los.post_sanction_workflow_state.sanction", "checker approved_at displayed in IST; not execution date"),
    "approved_credit.amount_in_words": ("approved credit amount", "exact rupees and paise in Indian currency words"),
    "schedule.total_interest": ("approved product-policy schedule", "scheduled payments minus approved principal, reconciled to rounded component rows"),
    "agreement.processing_fee_base": ("locked sanction fee snapshot", "charges[PROCESSING_FEE].base"),
    "agreement.processing_fee_gst": ("locked sanction fee snapshot", "charges[PROCESSING_FEE].gst"),
    "agreement.borrower_and_co_borrower_names": ("los.application_sections", "borrower and saved co-applicants; explicit absence checked"),
    "agreement.co_borrower_names": ("los.application_sections", "co_applicants_guarantors / legacy co_borrower"),
    "agreement.guarantor_names": ("los.application_sections", "co_applicants_guarantors / legacy guarantor"),
    "agreement.company_signatory_name": ("los.product_versions", "case product configuration.company_authorized_signatory.name"),
    "agreement.company_signatory_designation": ("los.product_versions", "case product configuration.company_authorized_signatory.designation"),
    "agreement.processing_fee_including_gst": ("locked sanction fee snapshot", "charges[PROCESSING_FEE].total; validated against base + GST"),
    "agreement.credit_life_cover": ("insurance.elections", "explicit elected or declined choice"),
    "agreement.insurance_premium_display": ("insurance.elections + insurance.plans", "elected approved plan premium or expressly declined"),
    "agreement.insurance_payment_basis": ("insurance.elections", "not applicable only for expressly declined insurance"),
    "application.loan_account_number": ("los.loan_numbers", "application_id -> loan_number"),
    "application.application_number": ("los.application_details", "id -> application_number"),
    "application.purpose": ("los.loan_requirement", "application_id -> purpose"),
    "borrower.full_name": ("los.application_sections", "application_id + section_code=borrower -> payload.full_name/name"),
    "borrower.pan": ("los.application_sections", "application_id + section_code=borrower -> payload.pan/pan_number"),
    "borrower.current_address": ("los.application_sections", "application_id + section_code=borrower -> payload.current_address/address"),
    "kyc.full_name": ("los.preops_case_state + los.application_sections", "kyc_results.pan.status + borrower payload.full_name/name"),
    "kyc.pan": ("los.preops_case_state + los.application_sections", "kyc_results.pan.status + borrower payload.pan/pan_number"),
    "kyc.current_address": ("los.preops_case_state + los.application_sections", "kyc_results.address.status + borrower payload.current_address/address"),
    "approved_credit.amount": ("los.credit_decisions / los.post_sanction_workflow_state", "approved FINAL_CREDIT_APPROVAL payload.approved_amount; fallback sanction.amount"),
    "approved_credit.tenure_months": ("los.credit_decisions / los.post_sanction_workflow_state", "approved payload.approved_tenure_months; fallback sanction.tenure_months"),
    "approved_credit.annual_interest_rate": ("los.credit_decisions / los.post_sanction_workflow_state", "approved payload.annual_rate_pct; fallback sanction.annual_interest_rate"),
    "approved_credit.emi": ("approved product-policy schedule", "calculate_schedule(...).emi"),
    "credit.sanction_validity_days": ("los.post_sanction_workflow_state.sanction", "valid_until - approved_at (calendar days)"),
    "schedule.apr_pct": ("approved product-policy schedule", "calculate_schedule(...).apr_pct"),
    "schedule.total_repayment": ("approved product-policy schedule", "sum(schedule.schedule[].payment)"),
    REPAYMENT_TABLE_KEY: ("approved product-policy schedule", "calculate_schedule(...).schedule"),
    "insurance.master_policy_number": ("insurance.elections + insurance.plans", "elected plan_id -> approved master_policy_number"),
    "fee_breakup.total_fees": ("los.post_sanction_workflow_state.fee_breakup / los.loan_requirement.product_fields", "total_fees"),
    "locked_fee_breakup.total_fees": ("los.post_sanction_workflow_state.fee_breakup / los.loan_requirement.product_fields", "total_fees"),
    "locked_fee_breakup.net_disbursal": ("los.post_sanction_workflow_state.fee_breakup / los.loan_requirement.product_fields", "net_disbursal"),
    "locked_fee_breakup.gross_sanctioned_amount": ("los.post_sanction_workflow_state.fee_breakup / los.loan_requirement.product_fields", "gross_sanctioned_amount"),
    "approved_fee_snapshot.total_fees": ("los.post_sanction_workflow_state.fee_breakup / los.loan_requirement.product_fields", "total_fees"),
    "approved_fee_snapshot.net_disbursal": ("los.post_sanction_workflow_state.fee_breakup / los.loan_requirement.product_fields", "net_disbursal"),
    "approved_fee_snapshot.gross_sanctioned_amount": ("los.post_sanction_workflow_state.fee_breakup / los.loan_requirement.product_fields", "gross_sanctioned_amount"),
}


def _source(path, context, has_custom_values=False, values=None):
    if has_custom_values and isinstance(values, Mapping) and path in values:
        return {"table": "documents.application_template_values", "key": f"application_id -> values_json.{path}"}
    if path in _KNOWN_SOURCES:
        table, key = _KNOWN_SOURCES[path]
        return {"table": table, "key": key}
    if path.startswith("schedule."):
        return {"table": "product_policy.calculate_schedule result", "key": path}
    if path.startswith("company."):
        return {"table": "effective approved company_profile policy", "key": path.removeprefix("company.")}
    if has_custom_values:
        return {"table": "documents.application_template_values", "key": f"application_id -> values_json.{path}"}
    if path.startswith("fee_breakup."):
        return {"table": "los.post_sanction_workflow_state.fee_breakup", "key": path}
    if path.startswith("application."):
        return {"table": "LOS case context builder", "key": path}
    return {"table": "document pack context builder", "key": path}


def _approved_term_source(field, source_data):
    payload_key = {"amount": "approved_amount", "tenure_months": "approved_tenure_months",
        "annual_interest_rate": "annual_rate_pct"}.get(field)
    payload = source_data.get("approved_credit_payload") or {}
    if payload_key and _present(payload.get(payload_key)):
        return {"table": "los.credit_decisions", "key": f"approved FINAL_CREDIT_APPROVAL payload.{payload_key}"}
    sanction_key = {"amount": "amount", "tenure_months": "tenure_months",
        "annual_interest_rate": "annual_interest_rate"}.get(field)
    if sanction_key:
        return {"table": "los.post_sanction_workflow_state", "key": f"sanction.{sanction_key} (fallback if credit payload absent)"}
    return _source(f"approved_credit.{field}", {}, False)


def build_pack_diagnostics(application_id: int, context: dict, templates: list[dict], *, template_values=None,
                           has_custom_values=False):
    """Return field presence, provenance and placeholder resolution without changing case data."""
    values = template_values if isinstance(template_values, Mapping) else context.get("template_values") or {}
    source_data = context.get("_diagnostic_source_data") or {}

    def item(field, value, source):
        return {"field": field, "exists": _present(value), "value": value,
            "table": source["table"], "key": source["key"]}

    kyc_fields = []
    borrower = source_data.get("borrower") or {}
    raw_borrower_values = {
        "full_name": borrower.get("full_name") or borrower.get("name"),
        "pan": borrower.get("pan") or borrower.get("pan_number"),
        "current_address": borrower.get("current_address") or borrower.get("address"),
    }
    for field in ("full_name", "pan", "current_address"):
        verified_value = (context.get("kyc") or {}).get(field)
        kyc_fields.append(item(field, verified_value, _source(f"kyc.{field}", context)))
        kyc_fields[-1]["stored_value_exists"] = _present(raw_borrower_values[field])
        kyc_fields[-1]["stored_value"] = raw_borrower_values[field]
        kyc_fields[-1]["verification"] = (source_data.get("kyc_results", {}).get(
            "address" if field == "current_address" else "pan", {}) or {}).get("status", "MISSING")

    credit = context.get("approved_credit") or {}
    credit_fields = []
    for field in ("amount", "tenure_months", "annual_interest_rate", "emi"):
        path = f"approved_credit.{field}"
        source = _approved_term_source(field, source_data) if field != "emi" else _source(path, context)
        credit_fields.append(item(field, credit.get(field), source))
    credit_fields.extend([
        item("sanction_validity_days", (values.get("credit") or {}).get("sanction_validity_days"),
             _source("credit.sanction_validity_days", context, has_custom_values, values)),
        item("loan_number", (values.get("application") or {}).get("loan_account_number"),
             _source("application.loan_account_number", context, has_custom_values, values)),
    ])
    approved_fee = context.get("approved_fee_breakup") or {}
    for field in ("total_fees", "net_disbursal", "gross_sanctioned_amount"):
        path = f"approved_fee_snapshot.{field}"
        credit_fields.append(item(path, approved_fee.get(field), _source(path, context)))

    sanction = source_data.get("sanction") or {}
    step_state = source_data.get("step_state") or {}
    sanction_info = {
        "status": step_state.get("Sanction Decision", "MISSING"),
        "table": "los.post_sanction_workflow_state",
        "key": "application_id -> step_state['Sanction Decision']",
        "locked_fee_breakup": {"exists": bool(context.get("fee_breakup_locked")),
            "value": context.get("locked_fee_breakup") or None,
            "table": "los.post_sanction_workflow_state.fee_breakup / los.loan_requirement.product_fields",
            "key": "sanction_fee_breakup + sanction_fee_breakup_locked_at; approved sanction fallback"},
        "sanction_dates": {"approved_at": sanction.get("approved_at"), "valid_until": sanction.get("valid_until")},
    }

    placeholders = []
    for template in templates:
        for path in sorted(set(PLACEHOLDER.findall(template.get("html_body") or ""))):
            value = template_value(values, path)
            if path == REPAYMENT_TABLE_KEY and value is not None:
                value = f"{len(values['schedule']['schedule'])} repayment rows"
            placeholders.append({"template": template.get("doc_code"), **item(
                path, value, _source(path, context, has_custom_values, values))})

    return {"application_id": application_id, "environment_scope": "development/test only",
        "kyc": kyc_fields, "credit_approval": credit_fields,
        "credit_approval_status": source_data.get("credit_decision_status") or "MISSING",
        "sanction_decision": sanction_info,
        "pack_data_builder_placeholders": placeholders}
