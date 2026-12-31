"""Read-only, committed LOS payout snapshots for the LMS consumer."""
from decimal import Decimal
import hashlib

from sqlalchemy import select

from app.shared.events.contracts import (
    ACCOUNTS_DISBURSEMENT_POSTED, ACCOUNTS_DISBURSEMENT_POSTED_VERSION, AccountsDisbursementPostedV1,
    DISBURSEMENT_COMPLETED, DISBURSEMENT_COMPLETED_VERSION, DisbursementCompletedV1,
    LOAN_READY_FOR_BOARDING, LOAN_READY_FOR_BOARDING_VERSION, LoanReadyForBoardingV1,
)

from app.shared.db import database, table


def boarding_candidates(*, after_id=0, limit=100, application_id=None):
    """Read completed workflow rows in keyset order; never call a payout adapter.

    Old legacy disbursements without the durable post-sanction events are not
    synthesized. The consumer checks the immutable identifiers and evidence.
    """
    state, cases, summary, numbers = (table("los", name) for name in (
        "post_sanction_workflow_state", "application_details", "los_summary", "loan_numbers"))
    statement = select(
        cases.c.id.label("application_id"), cases.c.application_number, cases.c.branch_id,
        cases.c.customer_id, state.c.payout, state.c.disbursement_approval,
        state.c.disbursement_request, state.c.payout_idempotency_key, state.c.sanction,
        numbers.c.loan_number, numbers.c.status.label("loan_number_status"),
        numbers.c.customer_id.label("lan_customer_id"), numbers.c.branch_id.label("lan_branch_id"),
        numbers.c.product_code.label("lan_product_code"),
    ).select_from(
        state.join(cases, cases.c.id == state.c.application_id)
        .join(summary, summary.c.application_id == cases.c.id)
        .outerjoin(numbers, numbers.c.application_id == cases.c.id)
    ).where(summary.c.stage == "Disbursal", summary.c.status == "Completed")
    if application_id is not None:
        statement = statement.where(cases.c.id == application_id)
    else:
        statement = statement.where(cases.c.id > after_id)
    with database("los").connect() as connection:
        return [dict(row) for row in connection.execute(
            statement.order_by(cases.c.id).limit(limit)).mappings()]


def payout_parties(context):
    """Use every saved party, not just the older single-signer projection."""
    signers = context.get("signers") or []
    parties = [{"role": "borrower", "name": item["name"]} for item in signers
               if item.get("role") == "borrower" and item.get("name")]
    for field, role in (("co_applicants", "co_borrower"), ("guarantors", "guarantor")):
        rows = context.get(field) or []
        if rows:
            parties.extend({"role": role, "name": item["full_name"], "party_id": item["party_id"]}
                           for item in rows)
        else:
            parties.extend({"role": role, "name": item["name"]} for item in signers
                           if item.get("role") == role and item.get("name"))
    return parties


def build_payout_event_intent(record, state, proposal, result, schedule, context, *, stamp, source_id=None,
                              source=None, branch=None, source_role=None):
    """Create the existing versioned, durable payout intent from approved snapshots."""
    fee = proposal["fee_breakup"]
    base = {"application_id": record["id"], "application_number": record["application_number"],
            "branch_id": record["branch_id"], "occurred_at": stamp, "simulated": True}
    gross = str(fee["gross_sanctioned_amount"])
    net = str(fee["net_disbursal"])
    gst = str(sum((Decimal(str(line.get("gst",0))) for line in fee.get("charges",[])),Decimal("0.00")))
    product = {"product_code": record["product_code"], "sub_product_code": record["sub_product_code"] or "STANDARD"}
    parties = payout_parties(context)
    mandate = state.get("enach") or {}
    fallback = state.get("fallback_payment") or {}
    mandate_summary = {"status": mandate.get("status"), "mode": mandate.get("mode"),
        "reference": mandate.get("mandate_reference"), "umrn": mandate.get("umrn"),
        "fallback": fallback.get("mode") if fallback.get("status") == "APPROVED" else None}
    # Do not invent UMRN for a test mandate.
    if mandate.get("mode") == "MOCK":
        mandate_summary["umrn"] = None
    suffix = result["idempotency_key"]
    accounts = AccountsDisbursementPostedV1(**base,event_id=f"{suffix}:accounts",
        gross_sanctioned_amount=gross, fee_lines=fee.get("charges",[]),
        total_fees=str(fee.get("total_fees",fee.get("total_charges"))),total_gst=gst,
        net_disbursal=net,utr=result["utr"])
    completed=DisbursementCompletedV1(**base,**product,event_id=f"{suffix}:disbursement",
        branch_name=(branch or {}).get("name"), sourcing_employee_id=source_id,
        sourcing_employee_name=(source or {}).get("full_name"),
        sourcing_employee_role=source_role,
        product_name=record["product"].get("product_name"), tenure_months=int(state["sanction"]["tenure_months"]),
        annual_interest_rate=str(state["sanction"]["annual_interest_rate"]), repayment_schedule=schedule.get("schedule",[]),
        gross_sanctioned_amount=gross,fee_lines=fee.get("charges",[]),total_gst=gst,net_disbursal=net,
        utr=result["utr"],bank_details_reference=hashlib.sha256(proposal["account_reference"].encode()).hexdigest(),
        beneficiary_name=proposal["beneficiary_name"],disbursement_date=proposal["disbursement_date"],
        parties=parties,mandate=mandate_summary)
    customer_number = (context.get("template_values", {}).get("application") or {}).get("customer_number")
    boarding=LoanReadyForBoardingV1(**base,**product,event_id=f"{suffix}:boarding",parties=parties,mandate=mandate_summary,
        loan_number=context.get("loan_number"), customer_id=record.get("customer_id"), customer_number=customer_number)
    return [{"name":name,"version":version,"payload":payload.model_dump(mode="json"),"status":"PENDING"}
            for name,version,payload in ((ACCOUNTS_DISBURSEMENT_POSTED,ACCOUNTS_DISBURSEMENT_POSTED_VERSION,accounts),
                (DISBURSEMENT_COMPLETED,DISBURSEMENT_COMPLETED_VERSION,completed),
                (LOAN_READY_FOR_BOARDING,LOAN_READY_FOR_BOARDING_VERSION,boarding))]
