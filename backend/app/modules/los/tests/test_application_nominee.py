from datetime import date

from app.modules.los.services.nominee import (application_nominee_payload, application_parties,
    downstream_nominee, sync_nominee_from_party, validate_nominee)


def test_application_party_list_includes_co_applicants_and_guarantors():
    parties = application_parties({"parties": [
        {"party_id": "co-1", "party_type": "CO_APPLICANT", "full_name": "Ravi", "relationship": "Brother"},
        {"party_id": "gu-1", "party_type": "GUARANTOR", "name": "Sita", "relation": "Mother"},
    ]})
    assert [(item["party_id"], item["party_type"], item["full_name"], item["relationship"])
            for item in parties] == [("co-1", "CO_APPLICANT", "Ravi", "Brother"), ("gu-1", "GUARANTOR", "Sita", "Mother")]


def test_legacy_party_is_normalized_and_nominee_reference_syncs_after_party_edit():
    party = application_parties({"co_applicant_name": "Ravi", "co_applicant_mobile": "9876543210"})[0]
    saved = {"nominee_party_id": party["party_id"], "nominee_name": "Old name"}
    party.update(full_name="Ravi Kumar", relationship="Brother", current_address="Hyderabad")
    assert sync_nominee_from_party(saved, party) == {
        "nominee_party_id": "CO_APPLICANT_1", "nominee_party_type": "CO_APPLICANT",
        "nominee_name": "Ravi Kumar", "nominee_date_of_birth": "", "nominee_relation": "Brother",
        "nominee_mobile": "9876543210", "nominee_address": "Hyderabad"}


def test_nominee_relationship_and_adult_age_follow_product_configuration():
    errors = validate_nominee({"nominee_selection": "OTHER", "nominee_name": "Child",
        "nominee_date_of_birth": "2010-12-16", "nominee_relation": "Friend", "nominee_mobile": "9",
        "nominee_address": "A"}, {"required": True, "allowed_relationships": ["Parent", "Child"],
        "minimum_age_years": 18}, date(2026, 12, 15))
    assert {item["field"] for item in errors} == {"nominee_relation", "nominee_date_of_birth"}


def test_saved_nominee_is_exposed_in_insurance_and_agreement_value_shape():
    nominee = application_nominee_payload({"nominee_party_id": "party-1", "nominee_party_type": "GUARANTOR",
        "nominee_name": "Sita", "nominee_date_of_birth": "1980-01-01", "nominee_relation": "Parent",
        "nominee_mobile": "9876543210", "nominee_address": "Hyderabad"})
    assert nominee == {"party_id": "party-1", "party_type": "GUARANTOR", "name": "Sita",
        "date_of_birth": "1980-01-01", "relationship": "Parent", "mobile": "9876543210",
        "address": "Hyderabad"}
    assert downstream_nominee(nominee, {"name": "Stale", "relationship": "Other"}) == nominee


def test_other_person_is_used_when_no_application_nominee_is_saved():
    assert downstream_nominee(None, {"name": "Other person", "relationship": "Sibling"}) == {
        "name": "Other person", "relationship": "Sibling"}
