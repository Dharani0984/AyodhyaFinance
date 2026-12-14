"""Pure validation helpers used by Application-stage lead intake."""
from decimal import Decimal
from app.modules.los.services.rule_registry import check_registered_rule


def valid_mobile(value):
    return check_registered_rule("APP_MOBILE_FORMAT", value)


def valid_pan(value):
    return check_registered_rule("APP_PAN_FORMAT", value)


def age_in_years(birth_date, on_date):
    return on_date.year - birth_date.year - ((on_date.month, on_date.day) < (birth_date.month, birth_date.day))


def product_limit_failures(product, amount, tenure_months):
    failures = []
    amount = Decimal(str(amount))
    if not check_registered_rule("APP_AMOUNT_LIMIT", amount, minimum=product.get("amount_min"), maximum=product.get("amount_max")) and product.get("amount_min") is not None and amount < Decimal(str(product["amount_min"])):
        failures.append({"rule_code": "AMOUNT_MIN", "actual": str(amount), "threshold": str(product["amount_min"])})
    if not check_registered_rule("APP_AMOUNT_LIMIT", amount, minimum=product.get("amount_min"), maximum=product.get("amount_max")) and product.get("amount_max") is not None and amount > Decimal(str(product["amount_max"])):
        failures.append({"rule_code": "AMOUNT_MAX", "actual": str(amount), "threshold": str(product["amount_max"])})
    if not check_registered_rule("APP_TENURE_LIMIT", tenure_months, minimum=product.get("tenure_min"), maximum=product.get("tenure_max")) and product.get("tenure_min") is not None and tenure_months < int(product["tenure_min"]):
        failures.append({"rule_code": "TENURE_MIN", "actual": tenure_months, "threshold": product["tenure_min"]})
    if not check_registered_rule("APP_TENURE_LIMIT", tenure_months, minimum=product.get("tenure_min"), maximum=product.get("tenure_max")) and product.get("tenure_max") is not None and tenure_months > int(product["tenure_max"]):
        failures.append({"rule_code": "TENURE_MAX", "actual": tenure_months, "threshold": product["tenure_max"]})
    return failures


def active_product_pan_matches(rows, product_code, pan):
    return [row for row in rows
        if row.get("product_code") == product_code and row.get("pan") == pan and pan
        and row.get("status") not in {"Rejected", "Cancelled", "Closed"}]


def matches_step_owner(owner_role, role_codes):
    if not owner_role:
        return False
    if isinstance(owner_role, str):
        allowed = {part.strip().upper() for part in __import__("re").split(r"[,/|+]", owner_role)}
    else:
        allowed = {str(part).upper() for part in owner_role}
    return bool(allowed.intersection({str(role).upper() for role in role_codes}))
