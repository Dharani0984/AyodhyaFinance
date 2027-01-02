"""Derived LD-14 fields from authoritative case records, never sample defaults.

This is only a value provider. Legal source release, signed document integrity,
fee validation and approved terms remain enforced by the document service.
"""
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


def _processing_fee(fee, locked):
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
    return total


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
    values = {
        "borrower_and_co_borrower_names": (
            "; ".join([borrower_name, *co_names]) if borrower_name and co_names is not None else None
        ),
        "co_borrower_names": ("; ".join(co_names) or "Not applicable") if co_names is not None else None,
        "guarantor_names": ("; ".join(guarantor_names) or "Not applicable") if guarantor_names is not None else None,
        "company_signatory_name": _text(signer.get("name")),
        "company_signatory_designation": _text(signer.get("designation")),
        "processing_fee_including_gst": _processing_fee(fee, fee_locked),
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
