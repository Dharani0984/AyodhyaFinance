"""Canonical LOS completion/business rule registry and evaluator.

Product and workflow masters supply policy values and enabled fields; this
module owns the executable rule shape, field mapping, labels and failure format.
"""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path


REGISTRY_PATH = Path(__file__).resolve().parent.joinpath("rules", "rule_registry.json")
with REGISTRY_PATH.open(encoding="utf-8") as registry_file:
    REGISTRY = json.load(registry_file)

STATIC_RULES = {item["rule_code"]: item for item in REGISTRY["rules"]}
TEMPLATES = REGISTRY["templates"]
CAM_RULES = REGISTRY.get("cam_rules", [])
SECTION_REQUIRED_FIELDS = REGISTRY.get("section_required_fields", {})

DOCUMENT_CODE_ALIASES = {
    "aadhaar_kyc": "aadhaar", "aadhar": "aadhaar", "aadhar_card": "aadhaar",
    "aadhaar_card": "aadhaar", "borrower_photo": "photograph", "photo": "photograph",
    "salary_slips_3m": "salary_slips", "bank_statements_6m": "bank_statement",
}


def normalize_document_code(value):
    """Normalize legacy product document keys to the category stored on uploads."""
    code = str(value or "").strip().casefold()
    return DOCUMENT_CODE_ALIASES.get(code, code)

FIELD_METADATA = {
    "full_name": ("Borrower", "field-full_name"), "mobile": ("Borrower", "field-mobile"),
    "email": ("Borrower", "field-email"), "date_of_birth": ("Borrower", "field-date_of_birth"),
    "pan": ("Borrower", "field-pan"),
    "pan_number": ("Borrower", "field-pan_number"), "aadhaar_last_four": ("Borrower", "field-aadhaar_last_four"),
    "occupation": ("Borrower", "field-occupation"), "current_address": ("Borrower", "field-current_address"),
    "current_pincode": ("Borrower", "field-current_pincode"), "permanent_address": ("Borrower", "field-permanent_address"),
    "permanent_pincode": ("Borrower", "field-permanent_pincode"), "residence_type": ("Borrower", "field-residence_type"),
    "years_at_residence": ("Borrower", "field-years_at_residence"), "marital_status": ("Borrower", "field-marital_status"),
    "dependants": ("Borrower", "field-dependants"),
    "employer_name": ("Financial", "field-employer_name"), "employer_type": ("Financial", "field-employer_type"),
    "designation": ("Financial", "field-designation"), "employment_since": ("Financial", "field-employment_since"),
    "employee_id": ("Financial", "field-employee_id"), "employment_type": ("Financial", "field-employment_type"),
    "gross_salary": ("Financial", "field-gross_salary"), "net_salary": ("Financial", "field-net_salary"),
    "salary_bank_name": ("Financial", "field-salary_bank_name"), "salary_account": ("Financial", "field-salary_account"),
    "reference_1_name": ("References", "field-reference_1_name"), "reference_1_relation": ("References", "field-reference_1_relation"),
    "reference_1_mobile": ("References", "field-reference_1_mobile"), "reference_2_name": ("References", "field-reference_2_name"),
    "reference_2_relation": ("References", "field-reference_2_relation"), "reference_2_mobile": ("References", "field-reference_2_mobile"),
    "communication_language": ("Communication", "field-communication_language"),
    "communication_channels": ("Communication", "field-communication_channels"),
    "requested_amount": ("Financial", "field-requested_amount"), "tenure_months": ("Financial", "field-tenure_months"),
    "visit_date": ("PSR", "field-visit_date"), "officer": ("PSR", "field-officer"), "visit_notes": ("PSR", "field-visit_notes"),
}
FIELD_LABELS = {
    "full_name": "Borrower full name", "mobile": "Mobile number", "email": "Email address",
    "date_of_birth": "Date of birth / incorporation", "pan_number": "PAN",
    "aadhaar_last_four": "Aadhaar last 4 digits", "occupation": "Occupation / business activity",
    "employer_name": "Employer name", "employer_type": "Employer type", "designation": "Designation",
    "employment_since": "Employed since", "employee_id": "Employee ID", "employment_type": "Employment type",
    "gross_salary": "Gross monthly salary", "net_salary": "Net salary", "salary_bank_name": "Salary bank account bank name",
    "salary_account": "Salary bank account available", "monthly_obligations": "Existing monthly obligations",
    "requested_amount": "Requested amount", "tenure_months": "Tenure", "reference_1_name": "Reference 1 name",
    "reference_1_relation": "Reference 1 relationship", "reference_1_mobile": "Reference 1 mobile number",
    "reference_2_name": "Reference 2 name", "reference_2_relation": "Reference 2 relationship",
    "reference_2_mobile": "Reference 2 mobile number", "communication_language": "Communication language",
    "communication_channels": "Communication channels", "nominee_name": "Nominee name",
    "nominee_date_of_birth": "Nominee date of birth", "nominee_relation": "Nominee relationship",
    "nominee_mobile": "Nominee mobile", "nominee_address": "Nominee address",
}


def registry_rules():
    """Return sorted executable rules; used by generated coverage tests/build lint."""
    return list(STATIC_RULES.values())


def validate_registry():
    codes = [rule.get("rule_code") for rule in REGISTRY.get("rules", [])]
    if len(codes) != len(set(codes)):
        raise ValueError("Rule registry contains duplicate rule_code values")
    for rule in REGISTRY.get("rules", []):
        for key in ("rule_code", "label", "check_function", "tab", "field", "severity", "step", "test_id"):
            if not rule.get(key):
                raise ValueError(f"Registry rule {rule.get('rule_code')} is missing {key}")
    cam_codes = [rule.get("rule_code") for rule in CAM_RULES]
    if len(cam_codes) != len(set(cam_codes)):
        raise ValueError("CAM registry contains duplicate rule_code values")
    if {rule.get("tab_code") for rule in CAM_RULES} != {"applicant", "income", "bureau", "bank_analysis", "eligibility", "proposed_terms", "risks"}:
        raise ValueError("CAM registry must map every CAM tab exactly once")
    for rule in CAM_RULES:
        for key in ("rule_code", "label", "check_function", "tab", "tab_code", "field", "severity", "step", "test_id"):
            if not rule.get(key):
                raise ValueError(f"CAM registry rule {rule.get('rule_code')} is missing {key}")
    credit_rules = REGISTRY.get("credit_rules", [])
    credit_codes = [rule.get("rule_code") for rule in credit_rules]
    if len(credit_codes) != len(set(credit_codes)):
        raise ValueError("Credit rule registry contains duplicate rule_code values")
    for rule in credit_rules:
        for key in ("rule_code", "label", "check_function", "tab", "field", "severity", "step"):
            if not rule.get(key):
                raise ValueError(f"Credit registry rule {rule.get('rule_code')} is missing {key}")
        if not rule.get("test_id") and not rule.get("test_gap"):
            raise ValueError(f"Credit registry rule {rule.get('rule_code')} must map a test or document the test gap")
    for key in ("required_field", "required_section", "required_document", "no_open_query"):
        template = TEMPLATES.get(key, {})
        for name in ("label", "check_function", "tab", "field", "severity", "step", "test_id"):
            if not template.get(name):
                raise ValueError(f"Registry template {key} is missing {name}")
    return True


def _dynamic_rule(template_name, rule_code, label, tab, field, step, **values):
    template = TEMPLATES[template_name]
    return {"rule_code": rule_code, "label": label,
            "check_function": template["check_function"], "tab": tab or template["tab"],
            "field": field or template["field"], "severity": template["severity"],
            "step": step or template["step"], "test_id": template["test_id"],
            "validation_message": template["label"].format(label=label), **values}


def build_application_rules(configuration):
    """Expand effective product/workflow config into concrete UI mapped rules."""
    rules = []
    app_config = configuration.get("application_stage") or {}
    sections = app_config.get("sections") or {}
    mandatory_sections = app_config.get("mandatory_sections", configuration.get("required_sections", []))
    configured_sections = dict(sections)
    for section_code in mandatory_sections:
        configured_sections.setdefault(section_code, {})
    future = {code for tab in app_config.get("tabs", []) if isinstance(tab, dict)
              and str(tab.get("required_at_stage", "Application")).upper().replace("-", "_") in ("PRE_OPS", "CREDIT")
              for code in tab.get("section_codes", [])}
    mandatory_sections = [code for code in mandatory_sections if code not in future]
    for section_code, section_rule in configured_sections.items():
        if section_code in future:
            continue
        if section_code == "co_applicants_guarantors":
            continue
        # Legacy products may declare only mandatory_fields. An explicit section
        # list or required=False still controls optional sections.
        fields_only = ("mandatory_sections" not in app_config and "required_sections" not in configuration
                       and bool(section_rule.get("mandatory_fields")))
        if section_code not in mandatory_sections and not section_rule.get("required", fields_only):
            continue
        required_keys = section_rule.get("mandatory_fields")
        if not required_keys:
            required_keys = SECTION_REQUIRED_FIELDS.get(section_code, [])
        for key in required_keys:
            tab, field = FIELD_METADATA.get(key, ("Application", f"field-{key}"))
            label = FIELD_LABELS.get(key, key.replace("_", " ").title())
            rules.append(_dynamic_rule("required_field", f"APP_{section_code}_{key}".upper(), label,
                tab, field, "Application Entry", section_code=section_code, field_key=key))
        for key in section_rule.get("must_be_true_fields", []):
            tab, field = FIELD_METADATA.get(key, ("Application", f"field-{key}"))
            label = FIELD_LABELS.get(key, key.replace("_", " ").title())
            rules.append(_dynamic_rule("required_field", f"APP_{section_code}_{key}_TRUE".upper(), label,
                tab, field, "Application Entry", section_code=section_code, field_key=key, must_be_true=True))
    for key, field_config in ((item.get("key"), item) for item in configuration.get("fields", [])):
        if field_config.get("required") and key:
            tab, field = FIELD_METADATA.get(key, ("Financial", f"field-{key}"))
            rules.append(_dynamic_rule("required_field", f"APP_PRODUCT_{key}".upper(),
                field_config.get("label") or key.replace("_", " ").title(), tab, field,
                "Application Entry", product_field=key, options=field_config.get("options")))
    for section_code in mandatory_sections:
        tab = {"borrower": "Borrower", "employment_income": "Financial", "loan_details": "Financial",
               "references": "References", "communication": "Communication", "psr": "PSR",
               "co_applicants_guarantors": "Co-applicants & Guarantors"}.get(section_code, "Application")
        rules.append(_dynamic_rule("required_section", f"APP_SECTION_{section_code}".upper(),
            section_code.replace("_", " ").title(), tab, f"section-{section_code}", "Application Entry",
            section_code=section_code))
    for code in configuration.get("required_documents", []):
        label = str(code).replace("_", " ").title()
        rules.append(_dynamic_rule("required_document", f"APP_DOCUMENT_{code}".upper(), label,
            "Documents", "document-category", "Documents Upload", document_code=str(code).lower()))
    return rules


def is_affirmative(value):
    """Accept the affirmative values used by both LOS financial forms."""
    return value in (True, 1) or (isinstance(value, str) and value.strip().casefold() in {"true", "1", "yes"})


def _present(value):
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return value is not None and str(value).strip() != ""


def psr_photos_complete(policy, photos):
    photos = photos or []
    types = set(policy.get("psr_photo_required_types") or [])
    present = {photo.get("photo_type") for photo in photos}
    minimum = policy.get("psr_photo_min_count")
    maximum = policy.get("psr_photo_max_count")
    return bool(types and types <= present and minimum and maximum and minimum <= len(photos) <= maximum)


def evaluate_application_rules(configuration, product_fields=None, sections=None, documents=None, queries=None, photos=None):
    """Evaluate all required completion rules with one status/error contract."""
    product_fields = product_fields or {}
    sections = sections or {}
    documents = documents or []
    queries = queries or []
    rules = build_application_rules(configuration or {})
    for rule in rules:
        kind = rule["check_function"]
        code = rule["rule_code"]
        done = False
        if kind == "required_value":
            if rule.get("product_field"):
                key = rule["product_field"]
                value = product_fields.get(key)
                if not _present(value):
                    # Product field keys may use the catalog names while the
                    # Application form stores their values in a section.
                    aliases = {"employment_start_date": "employment_since",
                               "gross_monthly_salary": "gross_salary",
                               "net_monthly_salary": "net_salary",
                               "salary_account_bank": "salary_bank_name"}
                    source_key = aliases.get(key, key)
                    value = next((section.get("payload", {}).get(source_key)
                                  for section in sections.values()
                                  if _present(section.get("payload", {}).get(source_key))), None)
            else:
                section = sections.get(rule.get("section_code"), {})
                payload = section.get("payload", {})
                key = rule.get("field_key")
                value = payload.get(key, product_fields.get(key))
            done = _present(value)
            if done and rule.get("options"):
                done = str(value) in {str(option) for option in rule["options"]}
            if done and rule.get("must_be_true"):
                done = is_affirmative(value)
        elif kind == "section_complete":
            done = sections.get(rule["section_code"], {}).get("completion_status") == "COMPLETE"
        elif kind == "document_present":
            done = any(normalize_document_code(document.get("category")) == normalize_document_code(rule["document_code"])
                       and document.get("review_status") != "REJECTED" for document in documents)
        item = {**rule, "done": done, "status": "Done" if done else "Missing"}
        if not done:
            item["error"] = f"{rule['tab']} tab · {rule.get('validation_message') or rule['label']}"
        rule["done"] = done
        rule["status"] = item["status"]
        if not done:
            rule["error"] = item["error"]
    policy = (configuration or {}).get("application_stage") or {}
    if "psr" in policy.get("mandatory_sections", []):
        done = psr_photos_complete(policy, photos)
        photo_rule = _dynamic_rule("required_section", "APP_PSR_PHOTOS", "Required visit photos",
                                   "PSR", "files", "PSR Upload", section_code="psr")
        photo_rule.update(done=done, status="Done" if done else "Missing")
        if not done:
            photo_rule["error"] = "PSR · Upload all mandatory visit photo types."
        rules.append(photo_rule)
    if any(query.get("status") in {"OPEN", "RESPONDED", "REOPENED"} for query in queries):
        rule = _dynamic_rule("no_open_query", "APP_NO_OPEN_QUERY", "Resolve open application queries",
            "Query", "query-subject", "Query Clearance")
        rule.update(done=False, status="Missing", error="Query tab · Resolve open application queries")
        rules.append(rule)
    error = None if rules else "Application readiness rules are not configured for this product"
    return {"items": rules, "required": len(rules), "complete": sum(bool(rule["done"]) for rule in rules),
            "ready": bool(rules) and all(rule["done"] for rule in rules), "error": error}


def application_document_requirements(checklist, readiness, documents, configuration=None):
    """Project approved catalogue entries and the exact Sales document rules.

    A pending review is not a missing upload. Match legacy codes using the
    same normalizer as Sales readiness; do not count duplicate uploads twice.
    """
    by_code = {}
    for specification in checklist or []:
        raw_code = specification.get("document_code") or specification.get("code")
        code = normalize_document_code(raw_code)
        if code:
            by_code.setdefault(code, {"code": code, "label": specification.get("name") or
                specification.get("document_type") or raw_code, "upload_code": raw_code,
                "mandatory": False, "rules": [], "allowed_formats": specification.get("allowed_formats") or [],
                "max_size_mb": specification.get("max_size_mb"),
                "applies_to": (specification.get("master_config") or {}).get("applies_to", [specification.get("applicant_type")])})
    for specification in configuration or []:
        raw_code = specification.get("document_code") or specification.get("code")
        code = normalize_document_code(raw_code)
        if code:
            by_code.setdefault(code, {"code": code, "label": specification.get("name") or raw_code,
                "upload_code": None, "mandatory": False, "rules": [], "allowed_formats": [],
                "max_size_mb": None, "configuration_reason": specification.get("configuration_reason")})
    for rule in (readiness or {}).get("items", []):
        if not rule.get("document_code"):
            continue
        code = normalize_document_code(rule["document_code"])
        item = by_code.setdefault(code, {"code": code, "label": rule["label"],
            "upload_code": None, "mandatory": False, "rules": [], "allowed_formats": [], "max_size_mb": None,
            "configuration_reason": "Not mapped to the active approved product version"})
        item["mandatory"] = True
        item["rules"].append({"rule_code": rule["rule_code"], "done": rule["done"]})
    for item in by_code.values():
        matching = [doc for doc in documents or []
                    if normalize_document_code(doc.get("category") or doc.get("document_code")) == item["code"]]
        usable = [doc for doc in matching if doc.get("review_status") != "REJECTED"]
        item["uploaded"] = all(rule["done"] for rule in item["rules"]) if item["mandatory"] else bool(usable)
        item["upload_count"] = len(matching)
        statuses = {doc.get("review_status") for doc in usable}
        item["review_status"] = ("VERIFIED" if statuses & {"VERIFIED", "ACCEPTED"} else
            "PENDING" if usable else "REJECTED" if matching else "NOT_UPLOADED")
    return sorted(by_code.values(), key=lambda item: (not item["mandatory"], item["label"]))


def missing_required_fields(rule, payload):
    """Section save validator using the registry's required-value semantics."""
    missing = [key for key in rule.get("mandatory_fields", []) if not _present(payload.get(key))]
    missing.extend(key for key in rule.get("must_be_true_fields", [])
                   if not is_affirmative(payload.get(key)))
    return list(dict.fromkeys(missing))


def section_validation_rule(configuration, section_code, configured_rule=None):
    """Return section completion requirements from product config + registry defaults."""
    configured_rule = configured_rule or ((configuration.get("application_stage") or {}).get("sections") or {}).get(section_code) or {}
    required = configured_rule.get("mandatory_fields")
    if not required:
        required = SECTION_REQUIRED_FIELDS.get(section_code, [])
    return {"mandatory_fields": list(required),
            "must_be_true_fields": list(configured_rule.get("must_be_true_fields", []))}


def check_registered_rule(rule_code, value=None, **context):
    """Execute scalar/policy validators through registered check_function keys."""
    rule = STATIC_RULES[rule_code]
    kind = rule["check_function"]
    try:
        numeric = Decimal(str(value))
        lower = Decimal(str(context.get("minimum"))) if context.get("minimum") is not None else None
        upper = Decimal(str(context.get("maximum"))) if context.get("maximum") is not None else None
    except (InvalidOperation, TypeError, ValueError):
        numeric, lower, upper = None, None, None
    if kind == "mobile_format":
        return isinstance(value, str) and len(value) == 10 and value.isdigit() and value[0] in "6789"
    if kind == "pan_format":
        if value is None:
            return True
        text = str(value).upper()
        return len(text) == 10 and text[:5].isalpha() and text[5:9].isdigit() and text[9].isalpha()
    if kind in {"amount_range", "tenure_range", "numeric_range"}:
        return numeric is not None and (lower is None or numeric >= lower) and (upper is None or numeric <= upper)
    if kind == "age_range":
        return numeric is not None and (lower is None or numeric >= lower) and (upper is None or numeric <= upper)
    if kind == "allowed_value":
        return value in context.get("allowed_values", [])
    if kind == "minimum_value":
        return numeric is not None and lower is not None and numeric >= lower
    if kind == "maximum_value":
        return numeric is not None and upper is not None and numeric <= upper
    if kind == "apr_not_below_nominal":
        apr, nominal = context.get("apr"), context.get("nominal")
        return apr is not None and nominal is not None and Decimal(str(apr)) >= Decimal(str(nominal))
    if kind == "fee_lock_or_kfs_reissue":
        return context.get("accepted") == context.get("current") or bool(context.get("kfs_reissued"))
    if kind == "configured_target":
        return value in context.get("configured_targets", [])
    if kind == "decimal_equal":
        return context.get("expected") is not None and context.get("actual") is not None and Decimal(str(context["expected"])) == Decimal(str(context["actual"]))
    if kind == "reason_code":
        return value in context.get("active_reason_codes", [])
    if kind == "different_employee":
        return context.get("maker") is not None and context.get("checker") is not None and str(context["maker"]) != str(context["checker"])
    if kind == "idempotent_once":
        return context.get("effect_count") == 1 and context.get("event_count") == 1
    if kind == "documents_accepted":
        required = {normalize_document_code(item) for item in context.get("required_documents") or [] if item}
        accepted = {normalize_document_code(item) for item in context.get("accepted_documents") or [] if item}
        return bool(required or context.get("party_requirements")) and required.issubset(accepted) and all(item["done"] for item in context.get("party_requirements", []))
    if kind == "consent_recorded":
        return bool(context.get("consent_recorded"))
    if kind == "kyc_verified":
        results = context.get("kyc_results") or {}
        return all(results.get(key, {}).get("status") in {"VERIFIED", "OVERRIDDEN"}
                   for key in ("pan", "aadhaar", "address", "bank_account"))
    if kind == "kyc_check_verified":
        results = context.get("kyc_results") or {}
        return results.get(rule.get("check"), {}).get("status") in {"VERIFIED", "OVERRIDDEN"}
    if kind == "screening_complete":
        screening = context.get("screening") or {}
        bureau = screening.get("bureau") or {}
        negative_list_ok = screening.get("negative_list_enabled", True) is False \
            or (bool(screening.get("negative_list_checked")) and not bool(screening.get("negative_list_skipped")))
        return bool(screening.get("dedupe_checked")) and negative_list_ok \
            and bureau.get("policy_decision") in {"PASS", "REFER", "FAIL"} \
            and (not screening.get("cersai_enabled") or screening.get("cersai_status") == "CLEAR")
    if kind == "no_open_query":
        return int(context.get("open_query_count", 0)) == 0
    raise KeyError(f"Unimplemented registry check function: {kind}")


PREOPS_STEP_RULES = {
    "Document Scrutiny": ("PREOPS_REQUIRED_DOCUMENTS",),
    "KYC Verification": ("PREOPS_KYC_CONSENT", "PREOPS_KYC_PAN", "PREOPS_KYC_AADHAAR", "PREOPS_KYC_ADDRESS", "PREOPS_KYC_BANK_ACCOUNT", "PREOPS_KYC_RESULTS"),
    "Screening (dedupe, bureau, CERSAI)": ("PREOPS_SCREENING_DECISION",),
    "Query Clearance": ("PREOPS_QUERY_CLEARANCE",),
}


def evaluate_preops_readiness(step, context=None):
    """Build and evaluate the visible checklist for a Pre-Ops step."""
    context = context or {}
    rule_codes = PREOPS_STEP_RULES.get(step)
    if not rule_codes:
        return {"items": [], "required": 0, "complete": 0, "ready": False,
                "error": f"No registered readiness rules exist for Pre-Ops step {step}"}
    values = {
        "PREOPS_REQUIRED_DOCUMENTS": ("documents_accepted", None),
        "PREOPS_KYC_CONSENT": ("consent_recorded", "CONSENTED" if context.get("consent_recorded") else None),
        "PREOPS_KYC_PAN": ("kyc_check_verified", "VERIFIED" if check_registered_rule("PREOPS_KYC_PAN", None, kyc_results=context.get("kyc_results")) else None),
        "PREOPS_KYC_AADHAAR": ("kyc_check_verified", "VERIFIED" if check_registered_rule("PREOPS_KYC_AADHAAR", None, kyc_results=context.get("kyc_results")) else None),
        "PREOPS_KYC_ADDRESS": ("kyc_check_verified", "VERIFIED" if check_registered_rule("PREOPS_KYC_ADDRESS", None, kyc_results=context.get("kyc_results")) else None),
        "PREOPS_KYC_BANK_ACCOUNT": ("kyc_check_verified", "VERIFIED" if check_registered_rule("PREOPS_KYC_BANK_ACCOUNT", None, kyc_results=context.get("kyc_results")) else None),
        "PREOPS_KYC_RESULTS": ("kyc_verified", "VERIFIED" if check_registered_rule(
            "PREOPS_KYC_RESULTS", None, kyc_results=context.get("kyc_results")) else None),
        "PREOPS_SCREENING_DECISION": ("screening_complete", "COMPLETE" if check_registered_rule(
            "PREOPS_SCREENING_DECISION", None, screening=context.get("screening")) else None),
        "PREOPS_QUERY_CLEARANCE": ("no_open_query", "CLEAR" if int(context.get("open_query_count", 0)) == 0 else None),
    }
    items = []
    for code in rule_codes:
        rule = STATIC_RULES[code]
        kind, value = values[code]
        done = check_registered_rule(code, value, **context)
        item = {**rule, "done": done, "status": "Done" if done else "Missing"}
        if not done:
            item["error"] = f"{rule['tab']} · {rule['label']}"
        if code == "PREOPS_REQUIRED_DOCUMENTS" and not done:
            missing = [entry["label"] for entry in context.get("party_requirements", []) if not entry["done"]]
            if missing:
                item["error"] += " · Verify " + ", ".join(missing) + " in Documents."
        items.append(item)
    return {"items": items, "required": len(items), "complete": sum(item["done"] for item in items),
            "ready": bool(items) and all(item["done"] for item in items), "error": None}


def preops_step_completion_state(step, completed_steps, readiness, explicit_state=None):
    """Never report a stored Pre-Ops completion without passing registered rules."""
    explicit = (explicit_state or {}).get(step)
    if explicit in {"Needs Redo", "Needs redo"}:
        return "Needs Redo"
    was_marked_complete = step in set(completed_steps or [])
    if was_marked_complete and readiness and readiness.get("ready") and not readiness.get("error"):
        return "Completed"
    if was_marked_complete:
        return "Needs Redo"
    return "Pending"


def incomplete_seeded_preops_completions(completed_steps, readiness_by_step):
    """Find stored seed completions that do not pass the registered readiness rules."""
    return [step for step in completed_steps or []
        if not (readiness_by_step.get(step) or {}).get("ready")
        or bool((readiness_by_step.get(step) or {}).get("error"))]


validate_registry()
