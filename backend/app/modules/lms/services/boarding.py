"""Validate and normalize committed payout evidence without recalculating a loan."""
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os

from app.shared.events.contracts import (
    DISBURSEMENT_COMPLETED, DISBURSEMENT_COMPLETED_VERSION, DisbursementCompletedV1,
    LOAN_READY_FOR_BOARDING, LOAN_READY_FOR_BOARDING_VERSION, LoanReadyForBoardingV1,
)


class BoardingBlocked(ValueError):
    """Safe operator-facing evidence failure (never includes raw event data)."""


def test_data_allowed():
    return os.getenv("ENVIRONMENT", "").strip().lower() in {"local", "development", "dev", "test", "testing", "uat"}


def require(condition, reason):
    if not condition:
        raise BoardingBlocked(reason)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def text_value(value, maximum, reason):
    require(isinstance(value, str) and bool(value.strip()) and len(value) <= maximum, reason)
    return value.strip()


def number(value, reason, places=2):
    try:
        result = Decimal(str(value))
        require(result.is_finite() and result >= 0 and result < Decimal(10) ** (18 - places)
                and result == result.quantize(Decimal(10) ** -places), reason)
        return result
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise BoardingBlocked(reason) from exc


def event(payout, name, version, model):
    rows = [item for item in payout.get("events", []) if item.get("name") == name]
    require(len(rows) == 1 and rows[0].get("version") == version, "Required versioned payout event is missing or duplicated.")
    try:
        return model.model_validate(rows[0]["payload"])
    except (ValueError, KeyError, TypeError) as exc:
        raise BoardingBlocked("Stored payout event has invalid data.") from exc


def schedule_snapshot(rows, tenure, principal):
    require(0 < tenure <= 1200 and len(rows) == tenure, "Final repayment schedule is incomplete.")
    outstanding = principal
    for i, row in enumerate(rows, 1):
        require(row.get("period") == i, "Final repayment schedule periods are inconsistent.")
        p, interest, payment, balance = (number(row.get(name), "Final repayment schedule has invalid amounts.")
                                         for name in ("principal", "interest", "payment", "balance"))
        require(abs(payment - p - interest) <= Decimal("0.01"), "Final repayment schedule totals do not match.")
        outstanding -= p
        # LOS independently rounds each monthly principal component to cents.
        require(abs(outstanding - balance) <= Decimal("0.01") * i, "Final repayment schedule principal does not match approved loan.")
    require(rows[-1]["balance"] is not None and number(rows[-1]["balance"], "Invalid closing balance.") == 0,
            "Final repayment schedule does not close the principal.")
    return rows


def verified_snapshot(source, expected_ready=None):
    payout = source.get("payout") or {}
    require(payout.get("status") == "SUCCESS", "Successful payout evidence is required.")
    require(payout.get("mode") == "MOCK", "Live payout verification is not integrated; this payout requires review.")
    require(test_data_allowed(), "Test payout cannot be boarded in this environment.")
    require(payout.get("post_documents") and payout.get("document_status") == "ISSUED",
            "Complete the post-disbursement documents in LOS.")
    approval, proposal = source.get("disbursement_approval") or {}, source.get("disbursement_request") or {}
    approval_id, maker, checker = (approval.get(field) for field in ("approval_id", "maker_id", "checker_id"))
    require(approval.get("status") == "APPROVED" and all(type(v) is int and v > 0 for v in (approval_id, maker, checker))
            and maker != checker, "Independent disbursement approval is missing.")
    # The existing LOS approval hash uses default JSON separators.
    proposal_hash = hashlib.sha256(json.dumps(proposal, sort_keys=True).encode()).hexdigest()
    require(approval.get("proposal_hash") == proposal_hash, "Approved payout request changed.")
    key = payout.get("idempotency_key")
    require(isinstance(key, str) and 0 < len(key) <= 100
            and key == proposal.get("idempotency_key") == source.get("payout_idempotency_key"),
            "Payout request reference does not match the approval.")
    completed = event(payout, DISBURSEMENT_COMPLETED, DISBURSEMENT_COMPLETED_VERSION, DisbursementCompletedV1)
    ready = event(payout, LOAN_READY_FOR_BOARDING, LOAN_READY_FOR_BOARDING_VERSION, LoanReadyForBoardingV1)
    require(completed.simulated and ready.simulated and completed.event_id == f"{key}:disbursement"
            and ready.event_id == f"{key}:boarding", "Payout event identity or test classification is inconsistent.")
    if expected_ready is not None:
        require(ready == expected_ready, "Boarding event differs from committed payout evidence.")
    for name in ("application_id", "application_number", "branch_id"):
        require(getattr(completed, name) == getattr(ready, name) == source[name], "Payout application or branch does not match.")
    require(completed.product_code == ready.product_code == source.get("lan_product_code")
            and completed.sub_product_code == ready.sub_product_code, "Payout product does not match the loan number.")
    loan_number = text_value(ready.loan_number, 32, "Final Credit approval loan number is missing.")
    require(source.get("loan_number_status") == "ACTIVE" and source.get("loan_number") == loan_number
            and source.get("lan_branch_id") == ready.branch_id, "Loan number is void, missing or belongs to another branch.")
    require(type(ready.customer_id) is int and ready.customer_id > 0
            and ready.customer_id == source.get("customer_id") == source.get("lan_customer_id"),
            "Customer identity is missing or does not match the approved loan number.")
    customer_number = text_value(ready.customer_number, 80, "Customer number is missing from payout evidence.")
    utr = text_value(completed.utr, 100, "Successful payout transaction reference is missing.")
    require(utr == payout.get("utr"), "Payout transaction reference does not match.")
    principal = number(completed.gross_sanctioned_amount, "Approved principal is invalid.")
    net = number(completed.net_disbursal, "Net disbursement is invalid.")
    fee = proposal.get("fee_breakup") or {}
    require(0 < net <= principal and principal == number(fee.get("gross_sanctioned_amount"), "Approved principal is missing.")
            == number(payout.get("gross_sanctioned_amount"), "Payout principal is missing.")
            and net == number(proposal.get("amount"), "Approved payout amount is missing.")
            == number(fee.get("net_disbursal"), "Approved net disbursement is missing.")
            == number(payout.get("net_disbursal"), "Payout net disbursement is missing."),
            "Payout does not match the approved gross and net amounts.")
    require(principal - net == number(fee.get("total_fees", fee.get("total_charges")), "Approved total fees are missing."),
            "Approved fees do not reconcile gross and net disbursement.")
    require(completed.fee_lines == fee.get("charges", []) == payout.get("fee_lines", []), "Payout fee lines do not match the approved snapshot.")
    gst = number(completed.total_gst, "Payout GST is invalid.")
    require(gst == sum((number(line.get("gst", 0), "Approved charge GST is invalid.") for line in completed.fee_lines), Decimal(0)),
            "Payout GST differs from approved charges.")
    require(completed.repayment_schedule == (payout.get("final_schedule") or {}).get("schedule"),
            "Repayment schedule differs from the issued payout schedule.")
    schedule = schedule_snapshot(completed.repayment_schedule, completed.tenure_months, principal)
    rate = number(completed.annual_interest_rate, "Approved interest rate is invalid.", 6)
    sanction = source.get("sanction") or {}
    final = payout.get("final_schedule") or {}
    require(rate < Decimal("1000000") and rate == number(sanction.get("annual_interest_rate"), "Approved interest rate is missing.", 6)
            and completed.tenure_months == int(sanction.get("tenure_months") or 0) == int(final.get("tenure_months") or 0)
            and principal == number(sanction.get("amount"), "Sanction principal is missing.")
            == number(final.get("amount"), "Final schedule principal is missing."),
            "Approved sanction terms differ from payout and final schedule.")
    require(completed.disbursement_date == payout.get("disbursement_date") == proposal.get("disbursement_date"),
            "Disbursement date differs from the approved request.")
    try:
        disbursed_on = date.fromisoformat(completed.disbursement_date)
    except ValueError as exc:
        raise BoardingBlocked("Disbursement date is invalid.") from exc
    require(ready.parties == completed.parties and ready.mandate == completed.mandate, "Party or mandate evidence differs between payout events.")
    parties = []
    for party in ready.parties:
        require(party.get("role") in {"borrower", "co_borrower", "guarantor"}, "Payout has an unknown party role.")
        row = {"role": party["role"], "name": text_value(party.get("name"), 200, "Party name is missing.")}
        if party.get("party_id"):
            row["party_id"] = text_value(party["party_id"], 100, "Party reference is invalid.")
        parties.append(row)
    borrowers = [row for row in parties if row["role"] == "borrower"]
    require(len(borrowers) == 1, "Exactly one borrower is required in payout evidence.")
    mandate = {name: (ready.mandate or {}).get(name) for name in ("status", "mode", "reference", "umrn", "fallback")}
    require(not (mandate["mode"] == "MOCK" and mandate["umrn"]), "A test mandate cannot carry a real UMRN.")
    return {
        "application_id": ready.application_id, "application_number": text_value(ready.application_number, 100, "Application number is missing."),
        "loan_number": loan_number, "customer_id": ready.customer_id, "customer_number": customer_number,
        "branch_id": ready.branch_id, "product_code": text_value(ready.product_code, 80, "Product code is missing."),
        "sub_product_code": text_value(ready.sub_product_code, 80, "Sub-product code is missing."),
        "borrower_name": borrowers[0]["name"], "gross_principal": principal, "net_disbursal": net,
        "annual_interest_rate": rate, "tenure_months": completed.tenure_months, "disbursement_date": disbursed_on,
        "utr": utr, "simulated": True, "parties": parties, "mandate": mandate,
        "fee_lines": completed.fee_lines, "total_gst": gst, "repayment_schedule": schedule,
        "approval_id": approval_id, "maker_id": maker, "checker_id": checker,
        "disbursement_event_id": completed.event_id, "boarding_event_id": ready.event_id,
        "source_hash": digest({"completed": completed.model_dump(mode="json"), "ready": ready.model_dump(mode="json"),
                               "approval": approval, "proposal_hash": proposal_hash}),
    }
