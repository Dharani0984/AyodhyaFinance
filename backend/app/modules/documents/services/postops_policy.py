"""Resolve Post-Ops requirements from the independently approved policy."""
from app.modules.documents.services.document_service import (
    has_guarantor,
    merge_html_templates,
    validate_document_pack,
)
from app.modules.documents.services.sanction_policy import merge_collected_values
from app.modules.documents.services.workflow_configuration import validate_rules


def resolve_postops_policy(config, templates, context, language):
    by_id = {row["id"]: row for row in templates}
    validate_rules(config["rules"], by_id, context["product_code"], language)
    rules = [rule for rule in config["rules"] if rule["generation_stage"] == "POST_OPS"]
    parties = {"borrower", "company"}
    for role in ("co_borrower", "guarantor"):
        if context.get(role) or context.get(role + "_required"):
            parties.add(role)
    if context["product_code"] == "PERSONAL_EMPLOYEE":
        consolidated = [r for r in rules if r["requirement"] == "MANDATORY" and r["condition"] == "ALWAYS"
                        and r["estamp"] and r["signing_method"] == "BOTH" and parties.issubset(r["signers"])]
        if len(consolidated) != 1:
            raise ValueError("Configure one mandatory consolidated loan document with stamping and all applicable signers.")
        deeds = [r for r in rules if r["condition"] == "GUARANTOR_EXISTS" and r["per_guarantor"]
                 and r["signing_method"] != "NONE" and "guarantor" in r["signers"]]
        if "guarantor" in parties and len(deeds) != 1:
            raise ValueError("Configure the conditional Deed of Guarantee for the guarantor.")
        if any(by_id[r["template_id"]]["doc_code"] in {"ABFPL/PL/LD-01", "ABFPL/PL/LD-02"} for r in rules):
            raise ValueError("Do not repeat standalone Sanction Order or KFS in the Post-Ops pack.")
    selected = []
    for rule in sorted(rules, key=lambda r: r["order"]):
        if rule["condition"] == "GUARANTOR_EXISTS" and "guarantor" not in parties:
            continue
        if rule["condition"] == "INSURANCE_OPTED" and context.get("insurance_election") != "OPT_IN":
            continue
        if rule["verification_stage"] != "POST_OPS":
            raise ValueError("Post-Ops documents must be verified within Post-Ops.")
        roles = [role for role in rule["signers"] if role in parties]
        if "joint_life_co_borrower" in rule["signers"]:
            raise ValueError("Joint-life signers belong to the Sanction insurance document.")
        if rule["signing_method"] != "NONE" and not roles:
            raise ValueError(f"Required signer details are missing for {rule['name']}.")
        selected.append(dict(by_id[rule["template_id"]], signers=roles, signing_method=rule["signing_method"],
                             estamp=rule["estamp"], requirement=rule["requirement"],
                             workflow_configuration_id=config["id"], workflow_configuration_version=config["version"]))
    if not selected:
        raise ValueError("No applicable approved Post-Ops documents are configured.")
    return selected


def prepare_configured_postops(context, language, *, stage="POST_OPS"):
    from sqlalchemy import select

    from app.shared.db import database, table
    configs = table("documents", "workflow_configurations")
    templates = table("documents", "template_versions")
    values = table("documents", "application_template_values")
    with database("documents").connect() as conn:
        policy = conn.execute(select(configs).where(configs.c.product_code == context["product_code"],
            configs.c.sub_product_code == (context.get("sub_product_code") or "STANDARD"),
            configs.c.language == language, configs.c.approval_status == "APPROVED"
            ).order_by(configs.c.version.desc()).limit(1)).mappings().one_or_none()
        if not policy:
            raise ValueError(f"No approved product document configuration for {context['product_code']} / {context.get('sub_product_code') or 'STANDARD'} / {language}. Ask an authorized master maker to select the approved templates in Masters > Products > Documents > Generated PDF rules, then a different Admin to approve the revision.")
        rows = conn.execute(select(templates).where(templates.c.id.in_(
            [rule["template_id"] for rule in policy["rules"]]))).mappings().all()
        collected = conn.execute(select(values.c.source, values.c.values_json).where(
            values.c.application_id == context["application"]["id"])).all()
    context = dict(context, template_values=merge_collected_values(context.get("template_values") or {}, collected))
    selected = (resolve_postops_policy(policy, rows, context, language) if stage == "POST_OPS"
                else resolve_post_disbursal_policy(policy, rows, context, language))
    failures = validate_document_pack(context, selected)
    if failures:
        raise ValueError("; ".join(row["message"] for row in failures))
    return context, selected


def render_configured_postops(context, language):
    context, selected = prepare_configured_postops(context, language)
    product = context.get("product") or {}
    return [(row, merge_html_templates([row], context["template_values"], font_path=product.get("telugu_font_path"),
        letterhead_html=product.get("letterhead_html", ""))["pdf"]) for row in selected]


def resolve_post_disbursal_policy(config, templates, context, language):
    by_id = {row["id"]: row for row in templates}
    validate_rules(config["rules"], by_id, context["product_code"], language)
    selected = []
    for rule in sorted(config["rules"], key=lambda item: item["order"]):
        if rule["generation_stage"] != "POST_DISBURSAL":
            continue
        if rule["condition"] == "GUARANTOR_EXISTS" and not has_guarantor(context):
            continue
        if rule["condition"] == "INSURANCE_OPTED" and context.get("insurance_election") != "OPT_IN":
            continue
        if rule["signing_method"] != "NONE" or rule["signers"] or rule["estamp"] or rule["verification_stage"] != "POST_DISBURSAL":
            raise ValueError("Post-disbursement documents must be unsigned and unstamped.")
        selected.append(dict(by_id[rule["template_id"]], signers=[], signing_method="NONE",
            requirement=rule["requirement"], workflow_configuration_id=config["id"],
            workflow_configuration_version=config["version"]))
    if not selected or (context["product_code"] == "PERSONAL_EMPLOYEE" and
        sum(item["requirement"] == "MANDATORY" for item in selected) < 2):
        raise ValueError("Configure the mandatory welcome letter and repayment schedule in the approved post-disbursement policy.")
    return selected


def render_post_disbursal(context, language):
    context, selected = prepare_configured_postops(context, language, stage="POST_DISBURSAL")
    product = context.get("product") or {}
    return [(row, merge_html_templates([row], context["template_values"], font_path=product.get("telugu_font_path"),
        letterhead_html=product.get("letterhead_html", ""))["pdf"]) for row in selected]
