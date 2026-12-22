"""Evidence ownership is explicit and can never refer to a party on another case."""
from fastapi import HTTPException
from sqlalchemy import or_, true

from app.modules.los.services.nominee import application_parties

BORROWER = "BORROWER"


def validate_document_party(reference, party_payload):
    reference = str(reference or "").strip()
    if not reference or reference == BORROWER:
        return reference or None
    parties = application_parties(party_payload)
    if len(reference) <= 128 and sum(
        reference == f"party:{party['party_id']}" and party["party_type"] in {"CO_APPLICANT", "GUARANTOR"}
        for party in parties
    ) == 1:
        return reference
    raise HTTPException(422, {"field": "party_reference", "message": "Select a saved party on this application."})


def case_checklist_evidence(documents):
    # Untagged historical documents keep their prior checklist semantics.
    if "party_reference" not in documents.c:
        return true()
    return or_(documents.c.party_reference.is_(None), documents.c.party_reference == BORROWER)


def is_case_checklist_evidence(document):
    return document.get("party_reference") in (None, BORROWER)


def master_party_requirements(checklist, party_payload, documents, verified=False):
    """Require each applicable saved party's own evidence for managed requirements."""
    from app.shared.rule_registry import normalize_document_code

    parties = application_parties(party_payload)
    results = []
    for item in checklist or []:
        config = item.get("master_config")
        if not config or not item.get("mandatory"):
            continue
        code = item.get("document_code") or item.get("code")
        for party in parties:
            role = {"CO_APPLICANT": "CO_BORROWER", "GUARANTOR": "GUARANTOR"}.get(party["party_type"])
            if role not in config["applies_to"]:
                continue
            reference = f"party:{party['party_id']}"
            done = any(normalize_document_code(doc.get("category") or doc.get("document_code")) ==
                       normalize_document_code(code) and doc.get("party_reference") == reference and
                       (doc.get("review_status") == "VERIFIED" if verified else doc.get("review_status") != "REJECTED")
                       for doc in documents)
            results.append({"document_code": code, "party_reference": reference,
                            "label": f'{item["name"]} · {party["full_name"]}', "done": done})
    return results


def validate_master_party(specification, reference, party_payload):
    config = specification.get("master_config") if specification else None
    if not config:
        return
    role = "BORROWER" if reference in (None, BORROWER) else next((
        {"CO_APPLICANT": "CO_BORROWER", "GUARANTOR": "GUARANTOR"}.get(party["party_type"])
        for party in application_parties(party_payload) if reference == f"party:{party['party_id']}"), None)
    if role not in config["applies_to"]:
        raise HTTPException(422, {"field": "party_reference", "message": "This document does not apply to the selected party."})


def borrower_requirement(item):
    config = item.get("master_config")
    return item.get("mandatory") and (not config or "BORROWER" in config["applies_to"])


def append_master_party_readiness(readiness, checklist, saved, documents):
    payload = saved.get("co_applicants_guarantors", {}).get("payload")
    for item in master_party_requirements(checklist, payload, documents):
        readiness["items"].append({**item, "rule_code": f'APP_PARTY_{item["document_code"]}_{item["party_reference"]}',
            "tab": "Documents", "field": "document-category", "step": "Documents Upload",
            "status": "Done" if item["done"] else "Missing",
            **({} if item["done"] else {"error": "Documents tab · Upload " + item["label"]})})
    readiness["required"] = len(readiness["items"])
    readiness["complete"] = sum(item["done"] for item in readiness["items"])
    readiness["ready"] = bool(readiness["items"]) and readiness["complete"] == readiness["required"]
