"""Config-driven product policy calculations; no business thresholds are embedded here."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import calendar

from sqlalchemy import select

from app.shared.db import database, table
from app.shared.rule_registry import check_registered_rule

CENT = Decimal("0.01")

def _money(value):
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)

def _effective(row, day, test_mode):
    status = row.get("approval_status", row.get("status"))
    allowed = {"APPROVED"}
    if test_mode:
        allowed |= {"DRAFT", "DRAFT_PENDING_APPROVAL", "PENDING_APPROVAL"}
    start, end = row.get("effective_from"), row.get("effective_to")
    return status in allowed and (start is None or start <= day) and (end is None or end >= day)

class ProductUnavailable(LookupError):
    """There is no effective product matching this request."""


def _resolve(application, test_mode=False):
    today = application.get("as_of_date") or date.today()
    if isinstance(today, str): today = date.fromisoformat(today)
    products, policies = table("product_policy", "products"), table("product_policy", "policies")
    code = application.get("product_code")
    subcode = application.get("sub_product_code") or "STANDARD"
    with database("product_policy").connect() as connection:
        product_rows = connection.execute(select(products).where(products.c.product_code == code,
            products.c.sub_product_code == subcode, products.c.is_active.is_(True))).mappings().all()
        product_rows = [dict(row) for row in product_rows if _effective(dict(row), today, test_mode)]
        if not product_rows and subcode != "STANDARD":
            product_rows = connection.execute(select(products).where(products.c.product_code == code,
                products.c.sub_product_code == "STANDARD", products.c.is_active.is_(True))).mappings().all()
            product_rows = [dict(row) for row in product_rows if _effective(dict(row), today, test_mode)]
        if not product_rows:
            raise ProductUnavailable(f"No effective approved product configuration for {code}/{subcode}")
        product = max(product_rows, key=lambda item: item["version"])
        rows = connection.execute(select(policies).where(
            policies.c.product_code.in_([code, "GLOBAL", "GLOBAL_DEFAULT"]))).mappings().all()
    effective = [dict(row) for row in rows if _effective(dict(row), today, test_mode)]
    resolved = {}
    for row in effective:
        previous = resolved.get(row["policy_key"])
        # Product-specific policy wins over GLOBAL; within a scope latest version wins.
        rank = (row["product_code"] == code, row["version"])
        if previous is None or rank > previous[0]:
            resolved[row["policy_key"]] = (rank, row)
    return product, {key: row for key, (_, row) in resolved.items()}, today

def _policy_value(row):
    value = row["policy_value"]
    if isinstance(value, dict) and "value" in value: return value["value"]
    return value

def _age_on(birth_date, on_date):
    if isinstance(birth_date, str): birth_date = date.fromisoformat(birth_date)
    return on_date.year - birth_date.year - ((on_date.month, on_date.day) < (birth_date.month, birth_date.day))

def evaluate_eligibility(application, test_mode=False):
    product, policies, today = _resolve(application, test_mode)
    config = product.get("configuration") or {}
    values = {key: _policy_value(row) for key, row in policies.items()}
    # Legacy Personal / Employee Loan policies used this name before the
    # canonical employer_min_months key was introduced.
    if "employer_min_months" not in values and "employment_min_current_job_months" in values:
        values["employer_min_months"] = values["employment_min_current_job_months"]
    # Product-specific policy overrides may also be stored on product configuration.
    rules = []
    def check(code, actual, threshold, passed, operator):
        rules.append({"rule_code": code, "actual_value": actual, "threshold": threshold,
                      "operator": operator, "passed": bool(passed)})
    required_policy_keys = set(config.get("required_policy_keys", []))
    required_policy_keys.update({"age_min_at_application_years", "age_max_at_application_years",
        "age_max_at_maturity_years", "foir_max_pct", "bureau_min_score"})
    if product.get("category") in {"SECURED", "VEHICLE"}:
        required_policy_keys.add("ltv_max_pct")
    if application.get("employment_type") is not None or application.get("months_with_current_employer") is not None:
        required_policy_keys.add("employer_min_months")
    for key in sorted(required_policy_keys):
        if key not in values:
            check("POLICY_REQUIRED_" + key.upper(), None, "APPROVED_POLICY_REQUIRED", False, "configured")
    dob = application.get("date_of_birth")
    if dob:
        age = _age_on(dob, today)
        min_age = values.get("age_min_at_application_years")
        max_age = values.get("age_max_at_application_years")
        if min_age is not None: check("AGE_MIN", age, min_age, check_registered_rule("APP_AGE_LIMIT", age, minimum=min_age), ">=")
        if max_age is not None: check("AGE_MAX_AT_APPLICATION", age, max_age, check_registered_rule("APP_AGE_LIMIT", age, maximum=max_age), "<=")
        maturity = application.get("maturity_date")
        if maturity is None and application.get("tenure_months") is not None:
            month_index = today.year * 12 + today.month - 1 + int(application["tenure_months"])
            maturity_month = month_index % 12 + 1
            maturity_year = month_index // 12
            maturity_day = min(today.day, calendar.monthrange(maturity_year, maturity_month)[1])
            maturity = date(maturity_year, maturity_month, maturity_day)
        if maturity:
            if isinstance(maturity, str): maturity = date.fromisoformat(maturity)
            maturity_age = _age_on(dob, maturity)
            max_maturity = values.get("age_max_at_maturity_years")
            if max_maturity is not None:
                check("AGE_MAX_AT_MATURITY", maturity_age, max_maturity, check_registered_rule("APP_AGE_LIMIT", maturity_age, maximum=max_maturity), "<=")
    elif any(values.get(key) is not None for key in ("age_min_at_application_years", "age_max_at_application_years", "age_max_at_maturity_years")):
        check("DATE_OF_BIRTH_REQUIRED", None, "date_of_birth", False, "required")
    amount = Decimal(str(application.get("requested_amount", 0)))
    if product.get("amount_min") is not None: check("AMOUNT_MIN", str(amount), str(product["amount_min"]), check_registered_rule("APP_AMOUNT_LIMIT", amount, minimum=product["amount_min"]), ">=")
    if product.get("amount_max") is not None: check("AMOUNT_MAX", str(amount), str(product["amount_max"]), check_registered_rule("APP_AMOUNT_LIMIT", amount, maximum=product["amount_max"]), "<=")
    tenure = application.get("tenure_months")
    if tenure is not None:
        if product.get("tenure_min") is not None: check("TENURE_MIN", tenure, product["tenure_min"], check_registered_rule("APP_TENURE_LIMIT", tenure, minimum=product["tenure_min"]), ">=")
        if product.get("tenure_max") is not None: check("TENURE_MAX", tenure, product["tenure_max"], check_registered_rule("APP_TENURE_LIMIT", tenure, maximum=product["tenure_max"]), "<=")
    for key, actual, code in (("foir_max_pct", application.get("foir_pct"), "FOIR_MAX"),
                              ("bureau_min_score", application.get("bureau_score"), "BUREAU_MIN_SCORE"),
                              ("ltv_max_pct", application.get("ltv_pct"), "LTV_MAX")):
        if key == "ltv_max_pct" and product.get("category") not in {"SECURED", "VEHICLE"}:
            continue
        threshold = values.get(key)
        if threshold is not None:
            if actual is None:
                if key == "foir_max_pct": passed = check_registered_rule("CREDIT_FOIR_LIMIT", None, maximum=threshold)
                elif key == "bureau_min_score": passed = check_registered_rule("CREDIT_BUREAU_SCORE", None, minimum=threshold)
                else: passed = False
                check(code, None, threshold, passed, "<=" if key != "bureau_min_score" else ">=")
            else:
                numeric = Decimal(str(actual)); bound = Decimal(str(threshold))
                if key == "foir_max_pct": passed = check_registered_rule("CREDIT_FOIR_LIMIT", numeric, maximum=bound)
                elif key == "bureau_min_score": passed = check_registered_rule("CREDIT_BUREAU_SCORE", numeric, minimum=bound)
                else: passed = numeric <= bound
                check(code, str(numeric), str(bound), passed,
                      "<=" if key != "bureau_min_score" else ">=")
    employer_rule = values.get("employer_min_months")
    if employer_rule is not None:
        months = application.get("months_with_current_employer")
        employment_type = str(application.get("employment_type") or "").strip().upper().replace(" ", "_")
        configured_field = next((field for field in config.get("fields", []) if field.get("key") == "employment_type"), {})
        allowed_employment_types = [str(value).strip().upper().replace(" ", "_") for value in (configured_field.get("options") or config.get("employment_types") or ["SALARIED"])]
        check("EMPLOYMENT_TYPE", application.get("employment_type"), allowed_employment_types,
              check_registered_rule("APP_EMPLOYMENT_TYPE", employment_type, allowed_values=allowed_employment_types), "in")
        check("EMPLOYER_TENURE_MIN", months, employer_rule,
              months is not None and check_registered_rule("APP_MIN_JOB_TENURE", months, minimum=employer_rule), ">=")
    return {"eligible": all(row["passed"] for row in rules), "rules": rules,
            "policy_versions": {"product": product["version"], **{key: row["version"] for key, row in policies.items()}},
            "is_draft": product["approval_status"] != "APPROVED" or any(row["status"] != "APPROVED" for row in policies.values())}

def _charge_rows(product, application, test_mode):
    maps, charges = table("product_policy", "charge_mappings"), table("product_policy", "charges")
    with database("product_policy").connect() as connection:
        ids = connection.execute(select(maps.c.charge_version_id).where(
            maps.c.product_version_id == product["id"], maps.c.is_applicable.is_(True))).scalars().all()
        if not ids: return []
        rows = connection.execute(select(charges).where(charges.c.id.in_(ids))).mappings().all()
    day = application.get("as_of_date") or date.today()
    if isinstance(day, str): day = date.fromisoformat(day)
    return [dict(row) for row in rows if _effective(dict(row), day, test_mode)]

def calculate_fees(application, test_mode=False):
    """Calculate charges deducted at payout from sanctioned principal.

    Event charges are included only when their charge code is present in the
    caller's selected_options. Login collection is deliberately unsupported.
    When rate and tenure are supplied, APR uses net payout as day-zero cash flow
    while scheduled payments continue to amortize the gross sanctioned amount.
    """
    product, policies, _ = _resolve(application, test_mode)
    charge_rows = _charge_rows(product, application, test_mode)
    principal = _money(application.get("sanctioned_amount", application.get("requested_amount", 0)))
    gst_rate = Decimal("0")
    for row in charge_rows:
        if row["charge_code"] == "GST_RATE":
            gst_rate = Decimal(str(row["value"] or 0)) / 100
    raw_options = application.get("selected_options", []) or []
    selected = set(raw_options if isinstance(raw_options, list) else
                   [key for key, value in raw_options.items() if value])
    actuals = application.get("actuals", {}) or {}
    charges = []
    total_fees = Decimal("0")
    for row in charge_rows:
        if row["charge_code"] == "GST_RATE":
            continue
        stage, calc = row["payable_stage"], row["calc_type"]
        rules = row.get("rules") or {}
        if stage == "EVENT" and row["charge_code"] not in selected:
            continue
        if rules.get("optional") and row["charge_code"] not in selected:
            continue
        if stage not in {"DISBURSAL_DEDUCTION", "DISBURSAL", "EVENT"}:
            continue
        if calc == "ACTUALS":
            quoted = Decimal(str(actuals.get(row["charge_code"], 0) or 0))
        elif calc == "PERCENT":
            quoted = principal * Decimal(str(row["value"] or 0)) / 100
        else:
            quoted = Decimal(str(row["value"] or 0))
        if row["max_cap"] is not None:
            cap = Decimal(str(row["max_cap"]))
            quoted = min(quoted, cap)
        inclusive = bool(row["gst_inclusive"])
        if not row["gst_applicable"] or not gst_rate:
            base, tax, total = quoted, Decimal("0"), quoted
        elif inclusive:
            total = quoted
            base = total / (1 + gst_rate)
            tax = total - base
        else:
            base = quoted
            tax = base * gst_rate
            total = base + tax
        base, tax, total = _money(base), _money(tax), _money(total)
        # Inclusive charges are capped at the customer-facing gross amount.
        if row["max_cap"] is not None and inclusive and total > _money(row["max_cap"]):
            total = _money(row["max_cap"])
            base = _money(total / (1 + gst_rate)) if row["gst_applicable"] and gst_rate else total
            tax = _money(total - base)
        if total == 0:
            continue
        charges.append({"charge_code": row["charge_code"], "name": row["name"],
            "stage": stage, "base": str(base), "gst": str(tax), "total": str(total),
            "refundable": bool(row["refundable"])})
        total_fees += total
    total_fees = _money(total_fees)
    net_disbursal = _money(principal - total_fees)
    if net_disbursal < 0:
        raise ValueError("Total fees cannot exceed the sanctioned amount")
    result = {"charges": charges, "total_fees": str(total_fees),
        "total_charges": str(total_fees), "net_disbursal": str(net_disbursal),
        "gross_sanctioned_amount": str(principal),
        "selected_options": sorted(selected), "actuals": {key: str(value) for key, value in actuals.items()},
        "as_of_date": str(application.get("as_of_date") or date.today().isoformat()),
        "policy_versions": {"product": product["version"],
            "charges": {row["charge_code"]: row["version"] for row in charge_rows},
            **{key: row["version"] for key, row in policies.items()}},
        "is_draft": product["approval_status"] != "APPROVED" or any(row["status"] != "APPROVED" for row in policies.values())}
    rate = application.get("annual_interest_rate", application.get("annual_interest_rate_pa"))
    months = application.get("tenure_months")
    if rate is not None and months is not None:
        if net_disbursal <= 0:
            raise ValueError("Net disbursal must be positive to calculate APR")
        schedule = calculate_emi_schedule(principal, rate, months,
            application.get("repayment_type") or product.get("repayment_type") or "EMI",
            apr_initial_amount=net_disbursal)
        result["apr_pct"] = schedule["apr_pct"]
    return result

def calculate_emi_schedule(principal, annual_rate_pct, tenure_months, repayment_type="EMI", apr_initial_amount=None):
    principal, rate, months = Decimal(str(principal)), Decimal(str(annual_rate_pct)) / 1200, int(tenure_months)
    if principal <= 0 or months <= 0 or rate < 0: raise ValueError("Principal and tenure must be positive; rate cannot be negative")
    monthly = rate
    if repayment_type == "EMI":
        emi = principal / months if monthly == 0 else principal * monthly * (1 + monthly) ** months / ((1 + monthly) ** months - 1)
        schedule=[]; balance=principal
        for period in range(1, months + 1):
            interest=balance*monthly; pay=emi if period < months else balance + interest
            principal_component=pay-interest; balance=max(Decimal("0"), balance-principal_component)
            schedule.append({"period": period, "payment": str(_money(pay)), "principal": str(_money(principal_component)),
                             "interest": str(_money(interest)), "balance": str(_money(balance))})
    elif repayment_type in {"BULLET", "INTEREST_ONLY"}:
        schedule=[]
        for period in range(1, months + 1):
            if repayment_type == "BULLET":
                interest = principal * monthly * months if period == months else Decimal("0")
                principal_component = principal if period == months else Decimal("0")
                payment = interest + principal_component
            else:
                interest = principal * monthly
                principal_component = principal if period == months else Decimal("0")
                payment = interest + principal_component
            schedule.append({"period":period,"payment":str(_money(payment)),"principal":str(_money(principal_component)),
                             "interest":str(_money(interest)),"balance":str(_money(principal-principal_component))})
        emi=schedule[0]["payment"]
    else: raise ValueError("Repayment type must be EMI, BULLET or INTEREST_ONLY")
    # Annualized effective APR from equal monthly cash-flow periods.
    def npv(candidate):
        initial_amount = principal if apr_initial_amount is None else Decimal(str(apr_initial_amount))
        return -float(initial_amount) + sum(float(Decimal(row["payment"])) / ((1 + candidate) ** row["period"]) for row in schedule)
    lo, hi = 0.0, 1.0
    while npv(hi) > 0 and hi < 100: hi *= 2
    for _ in range(100):
        mid=(lo+hi)/2
        if npv(mid) > 0: lo=mid
        else: hi=mid
    apr=(1+(lo+hi)/2)**12-1
    return {"repayment_type": repayment_type, "emi": str(emi if isinstance(emi,str) else _money(emi)),
            "schedule": schedule, "apr_pct": round(apr*100, 6)}

def calculate_tat(start, hours, branch_id):
    from app.modules.masters.public import add_working_hours
    return add_working_hours(start, hours, branch_id)
