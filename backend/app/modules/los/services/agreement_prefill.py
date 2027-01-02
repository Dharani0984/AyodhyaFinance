"""Derived LD-14 fields from authoritative case records, never sample defaults.

This is only a value provider. Legal source release, signed document integrity,
fee validation and approved terms remain enforced by the document service.
"""
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from app.modules.los.services.nominee import application_parties


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _money(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not amount.is_finite() or amount < 0 or amount >= Decimal("1e14"):
        return None
    # Never round an inconsistent source amount to make it look valid.
    if amount != amount.quantize(Decimal("0.01")):
        return None
    return f"{amount:.2f}"


def _name(person):
    if not isinstance(person, dict):
        return None
    return _text(person.get("full_name")) or _text(person.get("name"))


def _party_names(payload, legacy, kind, required):
    """Return names or an explicit absence, not an inferred absence.

    A current party list is authoritative; an inconsistent legacy row or
    incomplete current row must not silently disappear from a legal document.
    """
    payload = payload if isinstance(payload, dict) else {}
    key = "co_applicants" if kind == "CO_APPLICANT" else "guarantors"
    rows = payload.get("parties")
    explicit = isinstance(rows, list)
    if explicit:
        if any(not isinstance(row, dict) or not _name(row) or
               str(row.get("party_type") or "").strip().upper() not in ("CO_APPLICANT", "GUARANTOR")
               for row in rows):
            return None
    elif isinstance(payload.get(key), list):
        explicit = True
        if any(not isinstance(row, dict) or not _name(row) or
               str(row.get("party_type") or kind).strip().upper() != kind
               for row in payload[key]):
            return None
    people = [row for row in application_parties(payload) if row["party_type"] == kind]
    names = [row["full_name"] for row in people]
    old_name = _name(legacy)
    if legacy and not old_name:
        return None
    if old_name:
        if names and old_name.casefold() not in {name.casefold() for name in names}:
            return None
        if not names:
            if explicit:
                return None
            names = [old_name]
    if names:
        # Keep distinct parties even when two people have the same name.
        return names
    return [] if explicit and not required else None


def _processing_fee_parts(fee, locked):
    if not locked or not isinstance(fee, dict) or not isinstance(fee.get("charges"), list):
        return None
    charges = [row for row in fee["charges"] if isinstance(row, dict) and
               row.get("charge_code") == "PROCESSING_FEE"]
    # Exactly one accepted row; missing and duplicate charges are not zero.
    if len(charges) != 1:
        return None
    row = charges[0]
    base, gst, total = (_money(row.get(key)) for key in ("base", "gst", "total"))
    if None in (base, gst, total) or Decimal(base) + Decimal(gst) != Decimal(total):
        return None
    return {"base": base, "gst": gst, "total": total}


def document_date(value):
    """Format recorded dates in IST; naive timestamps are stored UTC. Never fabricate a date."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.strftime("%d-%m-%Y")
    try:
        if isinstance(value, str) and len(value) == 10:
            return date.fromisoformat(value).strftime("%d-%m-%Y")
        stamp = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        return stamp.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%d-%m-%Y")
    except (TypeError, ValueError, OverflowError):
        return None


_SMALL = ("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
          "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen")
_TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def _integer_words(number):
    if number < 20:
        return _SMALL[number]
    if number < 100:
        return _TENS[number // 10] + (" " + _SMALL[number % 10] if number % 10 else "")
    for scale, label in ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand"), (100, "Hundred")):
        if number >= scale:
            quotient, remainder = divmod(number, scale)
            return _integer_words(quotient) + " " + label + (" " + _integer_words(remainder) if remainder else "")
    return None


def amount_in_words(value):
    """Indian currency words without the surrounding Rupees / only text of the source."""
    amount = _money(value)
    if amount is None or Decimal(amount) <= 0:
        return None
    whole, paise = (int(part) for part in amount.split("."))
    return _integer_words(whole) + (" and " + _integer_words(paise) + " Paise" if paise else "")


def scheduled_interest(schedule, approved_amount):
    """Total paid minus approved principal; check rounded component totals."""
    rows = schedule.get("schedule") if isinstance(schedule, dict) else None
    if not isinstance(rows, list) or not rows or len(rows) > 1200:
        return None
    amount = _money(approved_amount)
    if amount is None or Decimal(amount) <= 0:
        return None
    interest = Decimal(0)
    principal_sum = Decimal(0)
    payments = Decimal(0)
    for row in rows:
        if not isinstance(row, dict):
            return None
        parts = [_money(row.get(key)) for key in ("payment", "principal", "interest")]
        if None in parts:
            return None
        payment, principal, row_interest = map(Decimal, parts)
        # Individual rounded principal and interest can differ from payment by one paisa.
        if abs(payment - principal - row_interest) > Decimal("0.01"):
            return None
        payments += payment
        principal_sum += principal
        interest += row_interest
    total = _money(schedule.get("total_repayment"))
    if total is None or payments != Decimal(total):
        return None
    expected_interest = payments - Decimal(amount)
    tolerance = Decimal("0.005") * len(rows)
    if abs(principal_sum - Decimal(amount)) > tolerance or abs(interest - expected_interest) > tolerance:
        return None
    return _money(expected_interest)


def agreement_prefill(*, borrower, parties_payload, co_borrower, guarantor,
                      product_configuration, fee, fee_locked, insurance):
    """Populate only fields with an unambiguous saved source.

    Missing execution particulars, rates/charge policy, grievance officer,
    repayment rules and legal clause variants remain unresolved rather than
    borrowing terms from an example. No state is written by this function.
    """
    config = product_configuration or {}
    co_names = _party_names(parties_payload, co_borrower, "CO_APPLICANT",
                            bool(config.get("co_borrower_required")))
    guarantor_names = _party_names(parties_payload, guarantor, "GUARANTOR",
                                   bool(config.get("guarantor_required")))
    borrower_name = _name(borrower)
    signer = config.get("company_authorized_signatory") or {}
    if not isinstance(signer, dict):
        signer = {}
    fee_parts = _processing_fee_parts(fee, fee_locked) or {}
    values = {
        "borrower_and_co_borrower_names": (
            "; ".join([borrower_name, *co_names]) if borrower_name and co_names is not None else None
        ),
        "co_borrower_names": ("; ".join(co_names) or "Not applicable") if co_names is not None else None,
        "guarantor_names": ("; ".join(guarantor_names) or "Not applicable") if guarantor_names is not None else None,
        "company_signatory_name": _text(signer.get("name")),
        "company_signatory_designation": _text(signer.get("designation")),
        "processing_fee_including_gst": fee_parts.get("total"),
        "processing_fee_base": fee_parts.get("base"),
        "processing_fee_gst": fee_parts.get("gst"),
    }
    insurance = insurance or {}
    election = insurance.get("election")
    status = insurance.get("election_status")
    if (election == "OPT_OUT" and status in {"DECLINED", "PENDING_CUSTOMER_ESIGN"}
            and _money(insurance.get("premium_total")) == "0.00"):
        values.update(credit_life_cover="Not opted", insurance_premium_display="0.00",
                      insurance_payment_basis="Not applicable")
    elif election == "OPT_IN" and status in {"ELECTED", "PENDING_CUSTOMER_ESIGN"}:
        # A recorded choice can be printed for signature; it is not confirmed
        # consent or evidence of issued insurance coverage.
        values["credit_life_cover"] = "Opted"
        if insurance.get("master_policy_number"):
            values["insurance_premium_display"] = _money(insurance.get("premium_total"))
    return values
