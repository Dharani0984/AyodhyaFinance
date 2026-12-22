"""One customer identity resolution path for borrower and additional parties."""
import re
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import or_, select

from app.shared.db import database, table


def resolve_customer(*, full_name, mobile=None, pan=None, email=None, profile=None,
                     lead_number=None, customer_type="INDIVIDUAL"):
    name = " ".join(str(full_name or "").split())
    pan = str(pan or "").strip().upper() or None
    phone = re.sub(r"[\s()-]", "", str(mobile or ""))
    if phone.startswith("+91") and len(phone) == 13:
        phone = phone[3:]
    elif phone.startswith("91") and len(phone) == 12:
        phone = phone[2:]
    if not name or (pan and not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan)):
        raise HTTPException(422, "Enter the customer's name and a valid PAN, if provided.")
    if phone and not re.fullmatch(r"[0-9]{10}", phone):
        raise HTTPException(422, "Enter a valid 10-digit customer mobile number.")
    phone = phone or None
    customers = table("customer", "customers")
    guard = table("customer", "customer_identity_guard")
    with database("customer").begin() as connection:
        # A shared row also protects absent matches; a SELECT alone cannot lock
        # a mobile identity that does not yet exist.
        if connection.execute(guard.update().where(guard.c.id == 1).values(
                revision=guard.c.revision + 1)).rowcount != 1:
            raise HTTPException(409, "Customer numbering is not ready. Ask the administrator to apply migrations.")
        predicates = []
        if pan:
            predicates.append(customers.c.onboarding_pan == pan)
        if phone:
            predicates.append(customers.c.mobile.in_([phone, "+91"+phone, "91"+phone]))
        if lead_number:
            predicates.append(customers.c.onboarding_lead_number == lead_number)
        matches = connection.execute(select(customers).where(or_(*predicates)).with_for_update()).mappings().all() if predicates else []
        if matches:
            existing = matches[0]
            old_profile = existing["onboarding_profile"] or {}
            dob = (profile or {}).get("date_of_birth")
            old_dob = old_profile.get("date_of_birth")
            if (len(matches) != 1 or name.casefold() != " ".join(existing["full_name"].split()).casefold()
                    or (pan and existing["onboarding_pan"] and pan != existing["onboarding_pan"])
                    or (dob and old_dob and str(dob) != str(old_dob))):
                raise HTTPException(409, "Customer identity matches conflicting records. Ask the authorised team to resolve the PAN or mobile.")
            changes = {}
            if pan and not existing["onboarding_pan"]:
                changes["onboarding_pan"] = pan
            if profile:
                enriched = {**profile, **{key: value for key, value in old_profile.items() if value not in (None, "")}}
                if enriched != old_profile:
                    changes["onboarding_profile"] = enriched
            if changes:
                connection.execute(customers.update().where(customers.c.id == existing["id"]).values(**changes))
            return existing["id"], existing["customer_code"]
        code = "CUS-" + uuid.uuid4().hex[:12].upper()
        result = connection.execute(customers.insert().values(customer_code=code,
            full_name=name, mobile=phone, email=email, customer_type=customer_type,
            onboarding_pan=pan, onboarding_profile=profile, onboarding_lead_number=lead_number,
            created_at=datetime.now(UTC).replace(tzinfo=None)))
        return result.inserted_primary_key[0], code


def number_case_parties(payload, previous, complete):
    """Resolve parties on completion; preserve server-assigned IDs on unchanged drafts."""
    from app.modules.los.services.nominee import application_parties
    source = payload.get("parties")
    if not isinstance(source, list):
        source = application_parties(payload)
    old = {str(item.get("party_id")): item for item in (previous or {}).get("parties", [])
           if isinstance(item, dict)}
    result = []
    for index, raw in enumerate(source):
        if not isinstance(raw, dict):
            continue
        party = {key: value for key, value in raw.items() if key not in {"customer_id", "customer_code"}}
        former = old.get(str(party.get("party_id")), {})
        same = all(str(party.get(k) or "").strip().casefold() == str(former.get(k) or "").strip().casefold()
                   for k in ("full_name", "mobile", "pan", "date_of_birth"))
        if same and former.get("customer_id") and former.get("customer_code"):
            party.update(customer_id=former["customer_id"], customer_code=former["customer_code"])
        elif complete:
            if not party.get("mobile") and not party.get("pan"):
                raise HTTPException(422, {"message": "Enter an identity for each party.",
                    "field_errors": [{"field": f"party_{index}_mobile", "message": "Enter a mobile number or PAN."}]})
            try:
                customer_id, code = resolve_customer(full_name=party.get("full_name"),
                    mobile=party.get("mobile"), pan=party.get("pan"),
                    profile={"date_of_birth": party.get("date_of_birth")})
            except HTTPException as exc:
                raise HTTPException(exc.status_code, {"message": str(exc.detail),
                    "field_errors": [{"field": f"party_{index}_mobile", "message": str(exc.detail)}]}) from exc
            party.update(customer_id=customer_id, customer_code=code)
        result.append(party)
    return {**payload, "parties": result}
