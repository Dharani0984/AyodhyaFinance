"""Resolve the approved Sanction policy without applying legacy pair rules."""
from app.modules.documents.services.workflow_configuration import validate_rules

KFS_CODE = "ABFPL/PL/LD-02"


def resolve_sanction_policy(config, templates, context, language):
    rules = config["rules"]
    by_id = {row["id"]: row for row in templates}
    validate_rules(rules, by_id, context["product_code"], language)
    sanction = [rule for rule in rules if rule["generation_stage"] == "SANCTION"]
    kfs = [rule for rule in sanction if by_id[rule["template_id"]]["doc_code"] == KFS_CODE]
    if context["product_code"] == "PERSONAL_EMPLOYEE":
        if len(kfs) != 1 or kfs[0]["requirement"] != "MANDATORY" or kfs[0]["condition"] != "ALWAYS":
            raise ValueError("Configure one mandatory KFS for Sanction.")
        if kfs[0]["estamp"] or kfs[0]["signing_method"] not in ("DIGITAL", "BOTH") or not {"borrower", "co_borrower"}.issubset(kfs[0]["signers"]):
            raise ValueError("KFS must support digital signing by borrower and co-applicants, without eStamp.")
        if any(by_id[rule["template_id"]]["doc_code"] == "ABFPL/PL/LD-01" for rule in sanction):
            raise ValueError("The standalone Sanction Order belongs in the consolidated Post-Ops document.")
        insurance = [rule for rule in sanction if rule["condition"] == "INSURANCE_OPTED"]
        if context.get("insurance_offered") and context.get("insurance_election") not in ("OPT_IN", "OPT_OUT"):
            raise ValueError("Record the customer's insurance election before issuing Sanction documents.")
        if context.get("insurance_election") == "OPT_IN":
            if not insurance or any(rule["signing_method"] not in ("DIGITAL", "BOTH") or
                    not {"borrower", "joint_life_co_borrower"}.issubset(rule["signers"]) for rule in insurance):
                raise ValueError("Configure the opted insurance document and required digital signers.")
    selected = []
    for rule in sorted(sanction, key=lambda item: (item["order"], item["template_id"])):
        if rule["condition"] == "INSURANCE_OPTED" and context.get("insurance_election") != "OPT_IN":
            continue
        if rule["condition"] == "GUARANTOR_EXISTS" and not context.get("guarantor"):
            continue
        if rule["verification_stage"] != "SANCTION":
            raise ValueError("Sanction documents must be verified during Sanction.")
        if rule.get("per_guarantor"):
            raise ValueError("Per-guarantor generation is supported in Post-Ops, not Sanction.")
        roles = []
        for role in rule["signers"]:
            if role in ("co_borrower", "guarantor") and not context.get(role) and not context.get(role + "_required"):
                continue
            if role == "joint_life_co_borrower":
                if not context.get("co_borrower"):
                    continue
                # Current election schema does not capture single vs joint-life.
                # Never silently treat a co-applicant as either insured or excluded.
                if context.get("insurance_joint_life") is None:
                    raise ValueError("Joint-life insurance election is not recorded. Confirm insured parties before generation.")
                if not context["insurance_joint_life"]:
                    continue
                role = "co_borrower"
            if role not in roles:
                roles.append(role)
        if rule["signing_method"] != "NONE" and not roles:
            raise ValueError(f"Required signer details are missing for {rule['name']}.")
        row = dict(by_id[rule["template_id"]], signers=roles, signing_method=rule["signing_method"],
                   estamp=rule["estamp"], workflow_configuration_id=config["id"],
                   workflow_configuration_version=config["version"], requirement=rule["requirement"])
        selected.append(row)
    if not selected:
        raise ValueError("No applicable approved Sanction documents are configured.")
    return selected


def merge_collected_values(approved, collected):
    """Only add non-authoritative fields collected by Pre-Ops or Credit."""
    values = dict(approved)
    for source, saved in collected:
        if source not in ("preops", "credit"):
            continue
        for key, value in (saved or {}).items():
            if not isinstance(key, str) or not key.startswith(source + "."):
                continue
            current = approved
            for part in key.split("."):
                if not isinstance(current, dict) or part not in current:
                    break
                current = current[part]
            else:
                continue
            if key not in approved and key != "credit.sanction_validity_days":
                values[key] = value
    return values


def render_configured_sanction_documents(context, language):
    from sqlalchemy import select
    from app.shared.db import database, table
    from app.modules.documents.services.document_service import merge_html_templates, validate_document_pack

    config_table = table("documents", "workflow_configurations")
    template_table = table("documents", "template_versions")
    values_table = table("documents", "application_template_values")
    with database("documents").connect() as conn:
        config = conn.execute(select(config_table).where(
            config_table.c.product_code == context["product_code"],
            config_table.c.sub_product_code == (context.get("sub_product_code") or "STANDARD"),
            config_table.c.language == language,
            config_table.c.approval_status == "APPROVED").order_by(config_table.c.version.desc()).limit(1)).mappings().one_or_none()
        if not config:
            raise ValueError("Approve a product, sub-product and language document configuration in Masters first.")
        templates = conn.execute(select(template_table).where(template_table.c.id.in_(
            [rule["template_id"] for rule in config["rules"]]))).mappings().all()
        values = merge_collected_values(context.get("template_values") or {}, conn.execute(
            select(values_table.c.source, values_table.c.values_json).where(
                values_table.c.application_id == context["application"]["id"])).all())
    context = dict(context, template_values=values)
    approved = resolve_sanction_policy(config, templates, context, language)
    failures = validate_document_pack(context, approved)
    if failures:
        raise ValueError("; ".join(item["message"] for item in failures))
    product = context.get("product") or {}
    return [(row, merge_html_templates([row], values, font_path=product.get("telugu_font_path"),
            letterhead_html=product.get("letterhead_html", ""))["pdf"]) for row in approved]
