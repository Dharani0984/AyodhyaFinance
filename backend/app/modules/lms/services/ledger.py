"""Opening principal and contractual schedule, not a general ledger or a receipt engine."""
from calendar import monthrange
from datetime import date
from decimal import Decimal

from app.modules.lms.services.boarding import BoardingBlocked, number, schedule_snapshot


CALENDAR_RULE = "MONTHLY_ANNIVERSARY_V1"


def anniversary(disbursed, period):
    """Anchor each period to original disbursement day, not prior clamped date."""
    year, month_zero = divmod(disbursed.year * 12 + disbursed.month - 1 + period, 12)
    month = month_zero + 1
    return date(year, month, min(disbursed.day, monthrange(year, month)[1]))


def schedule_view(account, opening):
    principal = account["gross_principal"]
    rows = schedule_snapshot(account["repayment_schedule"], account["tenure_months"], principal)
    dates = []
    explicit = any(row.get("due_date") is not None for row in rows)
    for row in rows:
        try:
            dates.append(date.fromisoformat(row["due_date"]) if explicit else anniversary(account["disbursement_date"], row["period"]))
        except (ValueError, TypeError, KeyError, OverflowError):
            dates.append(None)
    ready = (opening["calendar_rule"] == CALENDAR_RULE and all(d is not None for d in dates)
             and dates[0] > account["disbursement_date"] and all(x < y for x, y in zip(dates, dates[1:])))
    calendar_status = ("CONTRACTUAL" if explicit else "CALCULATED") if ready else "DATES_REQUIRED"
    totals = {field: sum((number(row[field], "Invalid issued instalment amount.") for row in rows), Decimal("0.00"))
              for field in ("payment", "principal", "interest")}
    # The approved schedule may round each instalment independently. Expose the
    # variance; never silently adjust the signed schedule or post interest.
    return {
        "calendar_status": calendar_status,
        "calendar_rule": opening["calendar_rule"],
        "calendar_message": ("Due dates use the approved disbursement-anniversary rule; short months use their final day."
                             if ready and not explicit else None if ready else
                             "Contractual dates are incomplete or inconsistent. Confirm the calendar before calculating arrears or DPD."),
        "instalments": [{**{k: row[k] for k in ("period", "payment", "principal", "interest", "balance")},
                         "due_date": dates[i].isoformat() if ready else None}
                        for i, row in enumerate(rows)],
        "scheduled_payment": str(totals["payment"]),
        "scheduled_principal": str(totals["principal"]),
        "scheduled_interest": str(totals["interest"]),
        "principal_rounding_difference": str(principal - totals["principal"]),
    }


def opening_values(account, recorded_at):
    return {"application_id": account["application_id"], "effective_date": account["disbursement_date"],
            "principal_debit": account["gross_principal"], "source_hash": account["source_hash"],
            "source_event_id": account["disbursement_event_id"], "recorded_at": recorded_at, "calendar_rule": CALENDAR_RULE}


def verify_opening(account, opening):
    if not opening or any(opening[key] != value for key, value in opening_values(account, account["boarded_at"]).items()
                          if key != "recorded_at"):
        raise BoardingBlocked("Opening principal evidence is missing or inconsistent. Ask the administrator to reconcile the LMS ledger.")
