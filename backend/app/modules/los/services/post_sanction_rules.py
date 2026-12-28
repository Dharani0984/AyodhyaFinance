"""Pure guards for maker-checker and locked-fee disbursement decisions."""
from app.modules.product_policy.public import fee_breakups_match, validate_net_payout


def sanction_workflow_owner_fix(flow):
    """Repair the legacy OPS acceptance owner only for enabled Sanction workflows.

    Preserve other custom ownership and all other workflow fields. This also
    protects existing cases while a database is awaiting the master migration.
    """
    from copy import deepcopy

    if (flow.get("post_sanction_workflow") or {}).get("enabled") is not True:
        return flow
    result = deepcopy(flow)
    sanction = next((stage for stage in result.get("stages", [])
                     if stage.get("label") == "Sanction"), None)
    if not sanction:
        return flow
    steps = sanction.get("steps", [])
    decision = next((step for step in steps if step.get("label") == "Sanction Decision"), {})
    if decision.get("owner_role") != "SANCTION":
        return flow
    for step in steps:
        if step.get("label") == "Customer Acceptance" and step.get("owner_role") == "OPS":
            step["owner_role"] = "SANCTION"
    return result


def lock_issued_sanction_snapshot(product_fields, sanction, fee_breakup, locked_at):
    """Persist the checker-approved sanction and its fee snapshot before customer acceptance."""
    fields = dict(product_fields or {})
    fields.update({
        "sanctioned_amount": sanction["amount"],
        "annual_interest_rate": sanction["annual_interest_rate"],
        "sanctioned_tenure_months": sanction["tenure_months"],
        "sanction_fee_breakup": dict(fee_breakup),
        "sanction_fee_breakup_locked_at": locked_at,
        "sanction_fee_breakup_kfs_reissue_required": False,
    })
    return fields


def sanction_fee_is_locked(fee_breakup, sanction, product_fields):
    """A checker-issued sanction locks fees; customer acceptance is not a prerequisite."""
    if not fee_breakup:
        return False
    sanction = sanction or {}
    product_fields = product_fields or {}
    accepted_snapshot_locked = bool(
        product_fields.get("sanction_fee_breakup") and product_fields.get("sanction_fee_breakup_locked_at")
    )
    issued_snapshot_locked = bool(sanction.get("approved_by") and sanction.get("approved_at"))
    return accepted_snapshot_locked or issued_snapshot_locked


def require_different_employee(maker_id, checker_id, label="maker and checker"):
    if maker_id is not None and int(maker_id) == int(checker_id):
        raise ValueError(f"{label} must be different employees")


def sanction_approval_mode(maker_id, approver_id, decision, single_approval_granted):
    """Same-employee issuance requires an effective grant; rejection still
    requires independent review. Other approval stages do not use this guard."""
    if int(maker_id) != int(approver_id):
        return "MAKER_CHECKER"
    if decision == "APPROVE" and single_approval_granted:
        return "SINGLE_APPROVAL"
    raise ValueError("Sanction maker and checker must be different employees unless Single Approval is granted")


def require_locked_fee_match(accepted_breakup, proposed_breakup):
    if not accepted_breakup or not proposed_breakup or not fee_breakups_match(accepted_breakup, proposed_breakup):
        raise ValueError("Fee breakup differs from the customer-accepted sanction KFS")
    return accepted_breakup


def require_net_payout(fee_breakup, payout_amount):
    return validate_net_payout(fee_breakup, payout_amount)


def issued_sanction_documents(state):
    """Use the issued document IDs, not unrelated uploads or older sanction versions."""
    sanction = state.get("sanction") or {}
    docs = [doc for doc in state.get("documents") or [] if doc.get("category") in {"SANCTION_ORDER", "KFS", "SANCTION_TEMPLATE"}]
    ids = sanction.get("document_ids")
    if ids is not None:
        return [doc for doc in docs if doc.get("id") in ids]
    # Existing issued sanctions predate document_ids; the generator appended two PDFs per category.
    return [doc for category in ("SANCTION_ORDER", "KFS")
            for doc in [item for item in docs if item["category"] == category][-2:]]


def sanction_document_manifest(state):
    docs = issued_sanction_documents(state)
    sanction = state.get("sanction") or {}
    if sanction.get("document_mode") == "CONSOLIDATED_PACK":
        ids = sanction.get("document_ids") or []
        slots = {doc.get("slot"): doc for doc in docs}
        expected_slots = {"agreement"} | ({"kfs"} if sanction.get("separate_kfs") else set()) | (
            {"insurance"} if sanction.get("insurance_included") else set())
        if (not sanction.get("approved_at") or not isinstance(sanction.get("pack_revision"), int)
                or not ids or len(ids) != len(docs) or len(slots) != len(docs)
                or len(set(ids)) != len(ids) or set(ids) != {doc.get("id") for doc in docs}
                or set(slots) != expected_slots):
            raise ValueError("Consolidated document manifest is incomplete.")
        for slot, doc in slots.items():
            signers = doc.get("signers") or []
            roles = [person.get("key") for person in signers]
            sections = doc.get("sections") or []
            if (doc.get("language") != sanction.get("document_language") or not doc.get("sha256")
                    or doc.get("signing_method") != "MANUAL" or not roles or None in roles
                    or len(set(roles)) != len(roles) or roles != doc.get("signer_roles")
                    or any(not person.get("name") for person in signers)
                    or not sections or any(not section.get("template_version_id") for section in sections)
                    or not isinstance(doc.get("estamp"), bool)):
                raise ValueError("Consolidated document source or signer manifest is incomplete.")
            stamp = doc.get("stamp_rule")
            if slot=="agreement":
                if (not stamp or not stamp.get("id") or stamp.get("document_type") != "AGREEMENT"
                        or stamp.get("required") is not doc["estamp"]):
                    raise ValueError("Approved agreement stamp rule is missing.")
            elif stamp or doc["estamp"]:
                raise ValueError("Unexpected stamp rule on the separate document.")
        kfs_count = sum(section.get("doc_code") == "ABFPL/PL/LD-02"
                        for doc in docs for section in doc["sections"])
        if kfs_count != 1 or not any(section.get("doc_code") == "ABFPL/PL/LD-14"
                                    for section in slots["agreement"]["sections"]):
            raise ValueError("Consolidated agreement or KFS section is missing or duplicated.")
        return {str(doc["id"]): doc["sha256"] for doc in docs}
    if sanction.get("document_mode") == "EXTERNAL_APPROVED_PDFS":
        ids = sanction.get("document_ids") or []
        if (not sanction.get("approved_at") or not sanction.get("external_issue_reference")
                or len(ids) != 2 or len(docs) != 2 or set(ids) != {doc.get("id") for doc in docs}
                or {doc["category"] for doc in docs} != {"SANCTION_ORDER", "KFS"}
                or any(not doc.get("sha256") or doc.get("language") != sanction.get("document_language")
                       or doc.get("source") != "EXTERNAL_APPROVED_PDF"
                       or doc.get("approval_reference") != sanction.get("external_issue_reference") for doc in docs)):
            raise ValueError("Externally issued Sanction Order and KFS manifest is incomplete")
        return {str(doc["id"]): doc["sha256"] for doc in docs}
    if sanction.get("document_mode") in {"APPROVED_TEMPLATES", "CONFIGURED_TEMPLATES"}:
        ids = sanction.get("document_ids") or []
        if (not sanction.get("approved_at") or not docs or len(ids) != len(docs)
                or set(ids) != {doc.get("id") for doc in docs}
                or len(set(ids)) != len(ids)
                or len({doc.get("doc_code") for doc in docs}) != len(docs)
                or any(not doc.get("doc_code") or not doc.get("template_version_id") or not doc.get("sha256")
                       or doc.get("language") != sanction.get("document_language") for doc in docs)):
            raise ValueError("Approved sanction document manifest is incomplete")
        if sanction.get("document_mode") == "CONFIGURED_TEMPLATES" and (
            not sanction.get("workflow_configuration_id") or any(
                doc.get("workflow_configuration_id") != sanction["workflow_configuration_id"]
                or doc.get("workflow_configuration_version") != sanction.get("workflow_configuration_version")
                or doc.get("signing_method") not in {"NONE", "DIGITAL", "MANUAL", "BOTH"}
                or not isinstance(doc.get("estamp"), bool)
                or (doc.get("signing_method") != "NONE" and not doc.get("signer_roles"))
                for doc in docs)):
            raise ValueError("Configured sanction document manifest is incomplete.")
        return {str(doc["id"]): doc["sha256"] for doc in docs}
    if (not sanction.get("approved_at")
        or any(sum(doc["category"] == category for doc in docs) != 2
               for category in ("SANCTION_ORDER", "KFS"))
        or any(not doc.get("id") or not doc.get("sha256") for doc in docs)
        or len({doc["id"] for doc in docs}) != 4):
        raise ValueError("Issued Sanction Order and KFS PDFs are incomplete; request authorized re-issuance")
    return {str(doc["id"]): doc["sha256"] for doc in docs}


def sanction_documents_reviewed(state):
    try:
        manifest = sanction_document_manifest(state)
    except ValueError:
        return False
    review = (state.get("sanction") or {}).get("document_review") or {}
    return bool(review.get("reviewed_by") and review.get("documents") == manifest)


def agreement_verification_requirements(settings, agreement):
    """Legacy 'signatures' means the already accepted Sanction, never later agreement signing."""
    checks = settings.get("agreement_verification_checks") or ["sanction_terms", "kfs", "fee_breakup", "signatures"]
    checks = ["sanction_acceptance" if key == "signatures" else key for key in checks]
    if agreement.get("configured_documents"):
        checks.extend(["parties", "schedule"])
    return list(dict.fromkeys(checks))
