"""Pure calculation and policy-matrix helpers for Credit workspace."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import datetime, timezone
from sqlalchemy import select
from app.shared.rule_registry import CAM_RULES, validate_registry


CAM_TAB_ORDER = ("applicant", "income", "bureau", "bank_analysis", "eligibility", "proposed_terms", "risks")
CAM_RULE_BY_TAB = {item["tab_code"]: item for item in CAM_RULES}


def super_admin_decision_denied(role_codes, authority_roles):
    """Super Admin visibility never substitutes for the matching decision role."""
    roles = {str(item).upper() for item in (role_codes or ())}
    authorities = {str(item).upper() for item in (authority_roles or ())} - {"SUPER_ADMIN", "ADMIN"}
    return "SUPER_ADMIN" in roles and not roles.intersection(authorities)


def cam_decimal(value, label):
    """Parse a user supplied CAM amount as a finite, non-negative Decimal."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError(f"{label} is required")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a valid number") from exc
    if not parsed.is_finite() or parsed < 0:
        raise ValueError(f"{label} must be zero or more")
    return parsed


def validate_cam_tab(tab, values, *, declared=None, saved_policy_preview=None):
    """Validate one saved CAM section; raised messages are safe to show in the UI."""
    validate_registry()
    if tab not in CAM_TAB_ORDER or tab not in CAM_RULE_BY_TAB:
        raise ValueError("Choose a valid Credit Appraisal tab")
    values = values or {}

    def amount(value, label, optional=False):
        if optional and value in (None, ""):
            return Decimal("0")
        try:
            parsed = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError(f"{label} must be a valid amount") from exc
        if not parsed.is_finite() or parsed < 0:
            raise ValueError(f"{label} cannot be negative")
        return parsed

    if tab == "applicant" and len(str(values.get("analyst_remarks", "")).strip()) < 2:
        raise ValueError("Applicant tab: enter analyst remarks")
    if tab == "income":
        assessed = values.get("assessed_values") or {}
        for key, label, optional in (("monthly_salary", "Assessed monthly salary", False),
                                     ("other_income", "Assessed other income", True),
                                     ("declared_obligations", "Assessed obligations", False)):
            amount(assessed.get(key), label, optional)
        declared = declared or {}
        def normalized_number(value):
            if value in (None, ""):
                return Decimal("0")
            try:
                return Decimal(str(value))
            except (InvalidOperation, TypeError, ValueError):
                return str(value)
        numeric_keys = {"monthly_salary", "other_income", "declared_obligations"}
        comparable = {key: normalized_number(assessed.get(key)) for key in numeric_keys}
        original = {key: normalized_number(declared.get(key)) for key in numeric_keys}
        comparable["employment_type"] = str(assessed.get("employment_type") or "")
        original["employment_type"] = str(declared.get("employment_type") or "")
        comparable["months_with_current_employer"] = normalized_number(assessed.get("months_with_current_employer"))
        original["months_with_current_employer"] = normalized_number(declared.get("months_with_current_employer"))
        if comparable != original and len(str(values.get("adjustment_reason", "")).strip()) < 2:
            raise ValueError("Income tab: enter a reason for changing declared values")
    if tab == "bureau" and values.get("reviewed") is not True:
        raise ValueError("Bureau tab: confirm that you reviewed the bureau summary")
    if tab == "bureau":
        if values.get("source") == "MANUAL":
            try:
                score = int(values.get("score"))
                active = int(values.get("active_loan_count"))
                overdue = Decimal(str(values.get("overdue_amount")))
                report_date = datetime.strptime(str(values.get("report_date")), "%Y-%m-%d").date()
            except (TypeError, ValueError, InvalidOperation) as exc:
                raise ValueError("Bureau tab: enter score, active loans, overdue amount and report date") from exc
            if not 300 <= score <= 900:
                raise ValueError("Bureau score must be between 300 and 900")
            if not 0 <= active <= 50:
                raise ValueError("Active loans must be between 0 and 50")
            if not overdue.is_finite() or overdue < 0:
                raise ValueError("Overdue amount cannot be negative")
            if report_date > datetime.now().date():
                raise ValueError("Bureau report date cannot be in the future")
            if len(str(values.get("active_loan_details", "")).strip()) < 2:
                raise ValueError("Bureau tab: add notes about active loans")
    if tab == "bank_analysis":
        for key, label in (("average_balance", "Average bank balance"),
                           ("salary_credit_count", "Salary credits count"),
                           ("salary_credit_average", "Average salary credit"),
                           ("bounce_count", "Bank bounce count"),
                           ("emi_debits", "Monthly EMI debits")):
            amount(values.get(key), label)
        for key, label in (("salary_credit_count", "Salary credits count"),
                           ("bounce_count", "Bank bounce count")):
            try:
                whole = Decimal(str(values.get(key)))
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise ValueError(f"{label} must be a valid whole number") from exc
            if not whole.is_finite() or whole != whole.to_integral_value():
                raise ValueError(f"{label} must be a whole number")
    if tab == "eligibility":
        preview = values.get("preview") or {}
        if not isinstance(preview.get("rules"), list):
            raise ValueError("Eligibility tab: run the policy check before continuing")
        if not saved_policy_preview or saved_policy_preview.get("rules") != preview.get("rules"):
            raise ValueError("Eligibility tab: refresh the approved policy result before saving")
        by_code = {str(item.get("rule_code")): item for item in values.get("deviations", [])}
        missing = [rule.get("rule_code") for rule in preview["rules"] if not rule.get("passed") and (
            not by_code.get(str(rule.get("rule_code")), {}).get("deviation_type") or
            not by_code.get(str(rule.get("rule_code")), {}).get("reason_code") or
            len(str(by_code.get(str(rule.get("rule_code")), {}).get("mitigant", "")).strip()) < 2)]
        if missing:
            raise ValueError("Eligibility tab: explain each failed rule with an approval type, reason and mitigant")
    if tab == "proposed_terms":
        quote = values.get("quote") or {}
        terms = values.get("terms") or {}
        if not quote.get("emi") or not quote.get("fees"):
            raise ValueError("Proposed terms tab: calculate EMI and fees before continuing")
        for key, label in (("amount", "Amount"),
                           ("annual_rate_pct", "Proposed annual rate"),
                           ("tenure_months", "Proposed tenure")):
            parsed = cam_decimal(terms.get(key), label) if key == "amount" else amount(terms.get(key), label)
            if parsed <= 0:
                raise ValueError(f"{label} must be greater than zero")
    if tab == "risks" and (len(str(values.get("risks", "")).strip()) < 10 or
                            len(str(values.get("mitigants", "")).strip()) < 10):
        raise ValueError("Risks and mitigants must each contain at least 10 characters")
    return True


def evaluate_cam_readiness(payload, completed_tabs, *, declared=None):
    """Drive the CAM checklist from the same rule registry as tab validation."""
    payload = payload or {}
    completed = set(completed_tabs or [])
    items = []
    for rule in CAM_RULES:
        code = rule["tab_code"]
        values = payload.get(code) or {}
        done = code in completed
        error = None
        if done:
            try:
                preview = ((payload.get("eligibility") or {}).get("preview") or {})
                validate_cam_tab(code, values, declared=declared,
                    saved_policy_preview=preview if code == "eligibility" else None)
            except ValueError as exc:
                done = False
                error = str(exc)
        items.append({**rule, "done": done, "status": "Done" if done else "Missing",
            "error": error or (None if done else f"{rule['tab']} needs to be completed")})
    return {"items": items, "required": len(items), "complete": sum(item["done"] for item in items),
        "ready": bool(items) and all(item["done"] for item in items),
        "error": None if items else "CAM readiness rules are not configured"}


def can_access_credit_queue(roles):
    allowed = {"CREDIT", "CREDIT_MANAGER", "CREDIT_ANALYST", "PRESANCTION",
               "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER", "ADMIN", "SUPER_ADMIN"}
    return bool(set(roles or ()).intersection(allowed))


def can_access_assigned_credit_case(roles, user_id, assigned_analyst_id):
    """Credit Analysts may read only cases assigned to their employee account."""
    role_set = set(roles or ())
    if role_set.intersection({"ADMIN", "SUPER_ADMIN", "CREDIT", "CREDIT_MANAGER", "PRESANCTION"}):
        return True
    return ("CREDIT_ANALYST" in role_set and user_id is not None and assigned_analyst_id is not None
            and int(user_id) == int(assigned_analyst_id))


def credit_analyst_role_codes(*configured_roles):
    """Merge product-specific analyst roles with supported legacy/current roles."""
    roles = {"CREDIT", "CREDIT_ANALYST"}
    for configured in configured_roles:
        if isinstance(configured, str):
            roles.add(configured.upper())
        elif configured:
            roles.update(str(role).upper() for role in configured if role)
    return sorted(roles)


def elapsed_tat_hours(stage_entered_at, created_at, reference=None):
    """Return a safe queue age when a legacy case lacks a stage timestamp."""
    started_at = stage_entered_at or created_at
    if started_at is None:
        return 0.0
    reference = reference or datetime.now(timezone.utc).replace(tzinfo=None)
    if getattr(started_at, "tzinfo", None) is not None:
        started_at = started_at.replace(tzinfo=None)
    if getattr(reference, "tzinfo", None) is not None:
        reference = reference.replace(tzinfo=None)
    return round(max(0, (reference - started_at).total_seconds()) / 3600, 1)


def workflow_credit_settings(configuration, product_code):
    """Return maker-checker approved Credit settings for one workflow product."""
    products = (configuration or {}).get("products") or {}
    flow = products.get(product_code)
    if flow is None:
        flow = next((value for code, value in products.items()
            if str(code).upper() == str(product_code).upper()), {})
    return dict((flow or {}).get("credit_workspace") or {})


def credit_case_deviation_data(case_deviations, policy_matrix):
    """Keep saved case deviations separate from the optional policy matrix."""
    matrix = policy_matrix
    if isinstance(matrix, dict) and "value" in matrix:
        matrix = matrix["value"]
    policy_rows = matrix.get("rules", []) if isinstance(matrix, dict) else matrix
    if not isinstance(policy_rows, list):
        policy_rows = []
    deviation_types = sorted({str(item.get("deviation_type")) for item in policy_rows
        if isinstance(item, dict) and item.get("deviation_type")
        and str(item.get("deviation_type")).upper() not in {"*", "ALL"}})
    saved_rows = [dict(row) for row in (case_deviations or [])]
    return saved_rows, deviation_types


def credit_queue_state_query(state_table, application_ids):
    """Build the queue state lookup as a Select before it reaches the connection."""
    ids = list(application_ids or []) or [-1]
    return select(state_table.c.application_id, state_table.c.assigned_analyst_id,
        state_table.c.priority, state_table.c.tat_due_at, state_table.c.tat_breached).where(
            state_table.c.application_id.in_(ids))


def credit_approval_inbox_query(approval_chain, applications, summary, requirements, products, state):
    """Build an approval inbox select with explicit, collision-free result keys."""
    chain_columns = ("id", "application_id", "chain_version", "level_order", "role_code", "status",
                     "assigned_to", "started_at", "decided_by", "decided_at", "decision", "remarks", "details")
    return select(*(approval_chain.c[name] for name in chain_columns),
        applications.c.application_number.label("application_number"),
        applications.c.branch_id.label("branch_id"),
        summary.c.status.label("case_status"), requirements.c.requested_amount,
        requirements.c.tenure_months, products.c.product_code, state.c.tat_due_at).select_from(
            approval_chain.join(applications, applications.c.id == approval_chain.c.application_id)
            .join(summary, summary.c.application_id == applications.c.id)
            .join(requirements, requirements.c.application_id == applications.c.id)
            .join(products, products.c.id == requirements.c.product_version_id)
            .outerjoin(state, state.c.application_id == applications.c.id)
        ).where(approval_chain.c.status == "PENDING", summary.c.stage == "Credit",
                summary.c.sub_stage == "Credit Approval").order_by(approval_chain.c.started_at)


def calculate_foir(monthly_income, monthly_obligations):
    income = Decimal(str(monthly_income or 0))
    obligations = Decimal(str(monthly_obligations or 0))
    if income <= 0:
        return None
    return (obligations * Decimal("100") / income).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def maximum_eligible_amount(monthly_income, monthly_obligations, max_foir_pct,
                            annual_rate_pct, tenure_months, product_min=None, product_max=None):
    income = Decimal(str(monthly_income or 0))
    obligations = Decimal(str(monthly_obligations or 0))
    foir = Decimal(str(max_foir_pct))
    annual_rate = Decimal(str(annual_rate_pct))
    months = int(tenure_months or 0)
    if income <= 0 or months <= 0 or annual_rate < 0:
        return Decimal("0.00")
    available_emi = max(Decimal("0"), income * foir / Decimal("100") - obligations)
    monthly_rate = annual_rate / Decimal("1200")
    factor = Decimal(months) if monthly_rate == 0 else ((1 + monthly_rate) ** months - 1) / (monthly_rate * (1 + monthly_rate) ** months)
    amount = (available_emi * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if product_max is not None:
        amount = min(amount, Decimal(str(product_max)))
    if product_min is not None and amount < Decimal(str(product_min)):
        return Decimal("0.00")
    return amount


def authority_for_amount(matrix, amount):
    """Select the first approved authority band covering the amount."""
    amount = Decimal(str(amount))
    bands = matrix.get("bands", matrix) if isinstance(matrix, dict) else matrix
    if not isinstance(bands, list):
        return None
    candidates = []
    for band in bands:
        if not isinstance(band, dict) or not band.get("role"):
            continue
        limit = band.get("max_amount")
        if limit is None or amount <= Decimal(str(limit)):
            candidates.append((Decimal(str(limit)) if limit is not None else Decimal("Infinity"), band))
    return min(candidates, key=lambda row: row[0])[1] if candidates else None


CREDIT_APPROVAL_ROLE_ORDER = ("CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER")
_CREDIT_APPROVAL_ROLE_ALIASES = {
    "CREDIT": "CREDIT_MANAGER", "REGIONAL_CREDIT_HEAD": "REGIONAL_CREDIT",
    "CHIEF_CREDIT": "CHIEF_CREDIT_OFFICER", "CCO": "CHIEF_CREDIT_OFFICER",
}


def credit_approval_chain(matrix, amount, deviation_roles=()):
    """Return ordered required roles and authority role for an approval case.

    The matrix is an approved product policy. Amount authority and every
    saved deviation approver role are evaluated independently; the higher
    configured level controls the chain.
    """
    amount_authority = authority_for_amount(matrix, amount)
    if not amount_authority:
        return {"roles": [], "required_role": None, "amount_role": None, "error": "Amount is outside approved authority bands"}
    role_order = list(CREDIT_APPROVAL_ROLE_ORDER)
    amount_role = str(amount_authority.get("role", "")).upper()
    amount_role = _CREDIT_APPROVAL_ROLE_ALIASES.get(amount_role, amount_role)
    involved = [amount_role, *(_CREDIT_APPROVAL_ROLE_ALIASES.get(str(role).upper(), str(role).upper())
        for role in deviation_roles if role)]
    unknown = [role for role in involved if role not in role_order]
    if unknown:
        return {"roles": [], "required_role": None, "amount_role": amount_role,
                "error": "Approval matrix is missing a required deviation authority level"}
    required_index = max(role_order.index(role) for role in involved)
    required_role = role_order[required_index]
    return {"roles": role_order[:required_index + 1], "required_role": required_role,
            "amount_role": amount_role, "error": None}


def approval_action_result(current_role, required_role, decision, target=None):
    """Resolve hierarchical approval progression without bypassing authority."""
    current = str(current_role or "").upper()
    required = str(required_role or "").upper()
    if decision == "REJECT":
        return {"final": True, "next_role": None, "status": "REJECTED"}
    if decision == "SEND_BACK":
        if target not in {"ANALYST", "PREVIOUS"}:
            raise ValueError("Choose the analyst or previous approver for send-back")
        return {"final": False, "next_role": target, "status": "SENT_BACK"}
    try:
        current_index = CREDIT_APPROVAL_ROLE_ORDER.index(current)
        required_index = CREDIT_APPROVAL_ROLE_ORDER.index(required)
    except ValueError:
        raise ValueError("Approval role is not configured")
    if decision == "ESCALATE":
        if current_index >= len(CREDIT_APPROVAL_ROLE_ORDER) - 1:
            raise ValueError("This is already the highest approval level")
        return {"final": False, "next_role": CREDIT_APPROVAL_ROLE_ORDER[current_index + 1], "status": "ESCALATED"}
    if decision != "APPROVE":
        raise ValueError("Choose a valid Credit Approval action")
    if current_index > required_index:
        raise ValueError("Approval role is above the configured required level")
    if current_index == required_index:
        return {"final": True, "next_role": None, "status": "APPROVED"}
    return {"final": False, "next_role": CREDIT_APPROVAL_ROLE_ORDER[current_index + 1], "status": "FORWARDED"}


def credit_approver_is_independent(user_id, cam_maker_id, recommender_id):
    """A checker must be a different employee from both upstream makers."""
    return user_id is not None and user_id != cam_maker_id and user_id != recommender_id


def credit_delegation_is_active(delegation, delegate_id, role_code, reference):
    """Check the dated, role-bound delegation at the point of approval."""
    if not delegation or delegation.get("revoked_at") is not None:
        return False
    if int(delegation.get("delegate_id", -1)) != int(delegate_id):
        return False
    if str(delegation.get("role_code", "")).upper() != str(role_code or "").upper():
        return False
    start, end = delegation.get("effective_from"), delegation.get("effective_to")
    if not start or not end or not reference:
        return False
    return start <= reference <= end


def deviation_authority(matrix, deviation_type, amount, count):
    """Choose configured deviation authority by type, amount, and open count."""
    rows = matrix.get("rules", matrix) if isinstance(matrix, dict) else matrix
    if not isinstance(rows, list):
        return None
    amount = Decimal(str(amount))
    matches = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("role"):
            continue
        if row.get("deviation_type") not in (None, "*", deviation_type):
            continue
        if row.get("max_amount") is not None and amount > Decimal(str(row["max_amount"])):
            continue
        if row.get("max_count") is not None and count > int(row["max_count"]):
            continue
        matches.append(row)
    return matches[0] if matches else None


def choose_analyst(candidates, amount, allocation, mode="MANUAL", analyst_id=None):
    """Apply configured amount caps and choose manual or least-workloaded analyst."""
    amount = Decimal(str(amount))
    eligible = []
    amount_limits = allocation.get("amount_limits", {})
    role_limits = allocation.get("role_amount_limits", {})
    default_limit = allocation.get("amount_limit")
    for candidate in candidates:
        cap_value = amount_limits.get(str(candidate["id"]))
        if cap_value is None:
            cap_value = role_limits.get(candidate.get("role_code"), default_limit)
        if cap_value is None or amount > Decimal(str(cap_value)):
            continue
        eligible.append(candidate)
    if mode == "MANUAL":
        return next((item for item in eligible if item["id"] == analyst_id), None)
    if mode == "ROUND_ROBIN" and eligible:
        return min(eligible, key=lambda item: (item.get("workload", 0), item["id"]))
    return None


def resolve_pricing_band(bands, bureau_score, amount):
    """Find the approved score/amount pricing band that applies to a case."""
    rows = bands.get("bands", bands) if isinstance(bands, dict) else bands
    if not isinstance(rows, list):
        return None
    amount = Decimal(str(amount))
    score = Decimal(str(bureau_score)) if bureau_score is not None else None
    matches = []
    for row in rows:
        if not isinstance(row, dict) or row.get("annual_rate_pct") is None:
            continue
        min_amount = row.get("min_amount")
        max_amount = row.get("max_amount")
        min_score = row.get("min_score")
        max_score = row.get("max_score")
        if min_amount is not None and amount < Decimal(str(min_amount)):
            continue
        if max_amount is not None and amount > Decimal(str(max_amount)):
            continue
        if min_score is not None and (score is None or score < Decimal(str(min_score))):
            continue
        if max_score is not None and (score is None or score > Decimal(str(max_score))):
            continue
        matches.append(row)
    return matches[0] if len(matches) == 1 else None
