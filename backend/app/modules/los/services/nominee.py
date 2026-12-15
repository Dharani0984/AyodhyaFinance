"""Normalize parties and validate/synchronize the Application-stage nominee."""
from datetime import date


def application_parties(payload):
    payload = payload if isinstance(payload, dict) else {}
    if isinstance(payload.get("parties"), list):
        rows = payload["parties"]
    else:
        rows = []
        for key, kind in (("co_applicants", "CO_APPLICANT"), ("guarantors", "GUARANTOR")):
            values = payload.get(key)
            if isinstance(values, list):
                rows.extend({**item, "party_type": item.get("party_type") or kind} for item in values if isinstance(item, dict))
        if not rows:
            for prefix, kind in (("co_applicant", "CO_APPLICANT"), ("guarantor", "GUARANTOR")):
                name = payload.get(f"{prefix}_name")
                if name:
                    rows.append({"party_id": f"{kind}_1", "party_type": kind, "full_name": name,
                        "date_of_birth": payload.get(f"{prefix}_date_of_birth"),
                        "relationship": payload.get(f"{prefix}_relation"),
                        "mobile": payload.get(f"{prefix}_mobile"),
                        "current_address": payload.get(f"{prefix}_address")})
    result = []
    for index, item in enumerate(rows):
        if not isinstance(item, dict):
            continue
        name = str(item.get("full_name") or item.get("name") or "").strip()
        if not name:
            continue
        party_type = str(item.get("party_type") or "CO_APPLICANT").strip().upper()
        result.append({"party_id": str(item.get("party_id") or f"{party_type}_{index + 1}"),
            "party_type": party_type, "full_name": name,
            "date_of_birth": str(item.get("date_of_birth") or item.get("dob") or "")[:10],
            "relationship": str(item.get("relationship") or item.get("relation") or "").strip(),
            "mobile": str(item.get("mobile") or item.get("mobile_number") or "").strip(),
            "current_address": str(item.get("current_address") or item.get("address") or "").strip()})
    return result


def _age_on(date_of_birth, reference_date):
    try:
        born = date.fromisoformat(str(date_of_birth)[:10])
    except (TypeError, ValueError):
        return None
    return reference_date.year - born.year - ((reference_date.month, reference_date.day) < (born.month, born.day))


def validate_nominee(payload, config, reference_date=None):
    payload = payload if isinstance(payload, dict) else {}
    config = config if isinstance(config, dict) else {}
    reference_date = reference_date or date.today()
    selected = bool(payload.get("nominee_party_id") or payload.get("nominee_selection") == "OTHER" or payload.get("nominee_name"))
    errors = []
    if config.get("required", True) and not selected:
        errors.append({"field": "nominee_selection", "message": "Choose a party or Other person."})
    if not selected:
        return errors
    for field, label in (("nominee_name", "Nominee name"), ("nominee_date_of_birth", "Date of birth"),
        ("nominee_relation", "Relationship"), ("nominee_mobile", "Mobile"), ("nominee_address", "Address")):
        if not str(payload.get(field) or "").strip():
            errors.append({"field": field, "message": f"{label} is required."})
    allowed = {str(item).strip().casefold() for item in config.get("allowed_relationships", [])}
    relationship = str(payload.get("nominee_relation") or "").strip()
    if relationship and allowed and relationship.casefold() not in allowed:
        errors.append({"field": "nominee_relation", "message": "Choose an allowed nominee relationship."})
    age = _age_on(payload.get("nominee_date_of_birth"), reference_date)
    try:
        minimum_age = int(config.get("minimum_age_years", 18))
    except (TypeError, ValueError):
        minimum_age = 18
    if age is None:
        errors.append({"field": "nominee_date_of_birth", "message": "Enter a valid nominee date of birth."})
    elif age < minimum_age:
        errors.append({"field": "nominee_date_of_birth", "message": f"Nominee must be at least {minimum_age} years old."})
    return errors


def sync_nominee_from_party(communication_payload, party):
    communication_payload = dict(communication_payload or {})
    if not party or str(communication_payload.get("nominee_party_id") or "") != str(party.get("party_id") or ""):
        return communication_payload
    communication_payload.update({
        "nominee_party_type": party.get("party_type"),
        "nominee_name": party.get("full_name"),
        "nominee_date_of_birth": party.get("date_of_birth"),
        "nominee_relation": party.get("relationship"),
        "nominee_mobile": party.get("mobile"),
        "nominee_address": party.get("current_address"),
    })
    return communication_payload


def application_nominee_payload(communication_payload):
    """Expose the saved nominee in the stable shape consumed by templates and insurance."""
    payload = communication_payload if isinstance(communication_payload, dict) else {}
    nominee = {
        "party_id": payload.get("nominee_party_id"),
        "party_type": payload.get("nominee_party_type"),
        "name": payload.get("nominee_name"),
        "date_of_birth": payload.get("nominee_date_of_birth"),
        "relationship": payload.get("nominee_relation"),
        "mobile": payload.get("nominee_mobile"),
        "address": payload.get("nominee_address"),
    }
    return nominee if nominee["name"] else None


def downstream_nominee(application_nominee, saved_nominee=None):
    """Carry the saved Application-stage nominee downstream, including linked-party edits."""
    if isinstance(application_nominee, dict) and application_nominee.get("name"):
        return dict(application_nominee)
    return dict(saved_nominee or application_nominee or {})
