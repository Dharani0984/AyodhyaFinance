"""Capture customer identity and address before lead conversion (not KYC verification)."""
from datetime import date
from decimal import Decimal, InvalidOperation
import re

from app.modules.los.services.application_rules import age_in_years

CHOICES = {
    "prefix": ("Mr", "Ms", "Mrs", "Dr", "Mx"),
    "gender": ("Male", "Female", "Other", "Prefer not to say"),
    "marital_status": ("Single", "Married", "Divorced", "Widowed", "Separated"),
    "residential_status": ("Resident", "Non-resident"),
    "occupation_type": ("Salaried", "Self-employed", "Other"),
    "income_category": ("Salary", "Business", "Pension", "Other"),
    "residence_type": ("OWNED", "RENTED", "FAMILY", "EMPLOYER", "OTHER"),
    "preferred_language": ("English", "Telugu", "Hindi", "Kannada", "Tamil", "Other"),
}
OCCUPATIONS = {
    "Salaried": ("Private employee", "Government employee", "Public sector", "Other salaried"),
    "Self-employed": ("Professional", "Business owner", "Trader", "Other self-employed"),
    "Other": ("Retired", "Homemaker", "Student", "Other"),
}
PROOFS = ("AADHAAR", "PASSPORT", "VOTER_ID", "DRIVING_LICENCE", "OTHER")
REQUIRED = ("prefix", "first_name", "last_name", "father_name", "mother_name", "gender",
            "marital_status", "residential_status", "occupation_type", "sub_occupation_type",
            "income_category", "email", "pan")
OPTIONAL = ("middle_name", "spouse_name", "industry_type", "nature_of_occupation",
            "occupation_since", "referred_customer_code", "experience_months", "monthly_income",
            "residence_type", "residence_months", "dependants", "qualification",
            "existing_association", "residence_location_category", "additional_income_quantum",
            "market_feedback", "gstin", "preferred_language")
ADDRESS_REQUIRED = ("house", "street", "landmark", "place", "pincode", "district", "proof")
ADDRESS_FIELDS = (*ADDRESS_REQUIRED, "landline")


def clean_draft(data):
    """Allowlisted strings only; calculated and master-derived values are never accepted."""
    if not isinstance(data, dict):
        return {"same_address": False}
    valid = {*REQUIRED, *OPTIONAL, *(f"{kind}_{key}" for kind in ("current", "permanent") for key in ADDRESS_FIELDS)}
    values = {key: value.strip()[:254] for key, value in data.items()
              if key in valid and isinstance(value, str)}
    values["same_address"] = data.get("same_address") is True
    return values


def validate_profile(data, lead, lookup, today=None):
    today = today or date.today()
    values = clean_draft(data)
    errors = {}
    for key in REQUIRED:
        if not values.get(key):
            errors[key] = "Required"
    for key, options in CHOICES.items():
        if values.get(key) and values[key] not in options:
            errors[key] = "Choose a listed option"
    if values.get("sub_occupation_type") not in OCCUPATIONS.get(values.get("occupation_type"), ()):
        errors["sub_occupation_type"] = "Choose a sub occupation for the selected occupation"
    if values.get("marital_status") == "Married" and not values.get("spouse_name"):
        errors["spouse_name"] = "Enter spouse name"
    if values.get("marital_status") != "Married":
        values.pop("spouse_name", None)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", values.get("email", "")):
        errors["email"] = "Enter a valid email address"
    values["email"] = values.get("email", "").lower()
    values["pan"] = values.get("pan", "").upper()
    if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", values["pan"]):
        errors["pan"] = "Enter a valid PAN format"
    if lead.get("pan") and values["pan"] != lead["pan"]:
        errors["pan"] = "PAN must match the registered lead"
    for key in ("experience_months", "residence_months", "dependants"):
        if values.get(key) and (not values[key].isdigit() or len(values[key]) > 4):
            errors[key] = "Enter a whole non-negative number (up to four digits)"
    if values.get("monthly_income"):
        try:
            income = Decimal(values["monthly_income"])
            if not income.is_finite() or income < 0 or income > Decimal("999999999999"):
                raise InvalidOperation
            values["monthly_income"] = str(income.quantize(Decimal("0.01")))
            values["yearly_income"] = str((income.quantize(Decimal("0.01")) * 12))
        except InvalidOperation:
            errors["monthly_income"] = "Enter a valid non-negative amount"
    if values.get("occupation_since"):
        try:
            if date.fromisoformat(values["occupation_since"]) > today:
                raise ValueError
        except ValueError:
            errors["occupation_since"] = "Enter a valid date no later than today"
    if values.get("gstin") and not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]", values["gstin"].upper()):
        errors["gstin"] = "Enter a valid GSTIN format"
    values["full_name"] = " ".join(values.get(key, "") for key in ("first_name", "middle_name", "last_name")).strip()
    values["full_name"] = " ".join(values["full_name"].split())
    if len(values["full_name"]) > 200:
        errors["first_name"] = "Combined name must be at most 200 characters"
    dob = lead.get("date_of_birth")
    if not isinstance(dob, date) or dob >= today:
        errors["date_of_birth"] = "Correct the date of birth on the lead first"
    else:
        values["date_of_birth"] = dob.isoformat()
        values["age"] = age_in_years(dob, today)
    values.update(mobile=lead["mobile"], customer_type="INDIVIDUAL")
    for kind in ("current", "permanent"):
        if kind == "permanent" and values["same_address"]:
            for key in ADDRESS_FIELDS:
                values[f"permanent_{key}"] = values.get(f"current_{key}", "")
        for key in ADDRESS_REQUIRED:
            name = f"{kind}_{key}"
            if not values.get(name):
                errors[name] = "Required"
        if values.get(f"{kind}_proof") not in PROOFS:
            errors[f"{kind}_proof"] = "Choose an address proof type"
        pin = values.get(f"{kind}_pincode", "")
        location = lookup(pin) if re.fullmatch(r"[0-9]{6}", pin) else None
        if not location:
            errors[f"{kind}_pincode"] = "Choose a pincode configured in Geography masters"
        else:
            values[f"{kind}_state"] = location["state"]
            values[f"{kind}_city"] = location["city"]
    if values["same_address"]:
        errors = {k: v for k, v in errors.items() if not k.startswith("permanent_")}
    return values, errors


def borrower_projection(profile):
    """Retain the detailed snapshot and supply the fields used by LOS readiness."""
    values = dict(profile)
    for kind in ("current", "permanent"):
        values[f"{kind}_address"] = ", ".join(profile[f"{kind}_{key}"] for key in
            ("house", "street", "landmark", "place", "city", "district", "state", "pincode"))
    values["years_at_residence"] = str(Decimal(profile.get("residence_months") or "0") / 12) if profile.get("residence_months") else ""
    return values
