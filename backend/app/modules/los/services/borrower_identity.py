"""Normalize borrower identity aliases shared by KYC and document workflows."""

from datetime import datetime


def current_borrower_address(borrower):
    """Return the saved residential address under any supported legacy field name."""
    values = borrower if isinstance(borrower, dict) else {}
    for key in ("current_address", "address", "residential_address"):
        value = values.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def normalize_birth_date(value):
    """Normalize the date formats accepted in intake and KYC screens to ISO."""
    if value is None or not str(value).strip():
        return None
    raw = str(value).strip()
    for date_format in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(raw, date_format).date().isoformat()
        except ValueError:
            continue
    return None
