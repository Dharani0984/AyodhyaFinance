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
