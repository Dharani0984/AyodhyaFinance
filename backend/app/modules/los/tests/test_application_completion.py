import pytest
from app.shared.rule_registry import evaluate_application_rules


@pytest.mark.parametrize("status", ["OPEN", "RESPONDED", "REOPENED"])
def test_application_queries_block_until_cleared(status):
    config = {"required_documents": ["AADHAAR"]}
    docs = [{"category": "aadhaar", "review_status": "UPLOADED"}]
    assert evaluate_application_rules(config, documents=docs, queries=[{"status": "CLEARED"}])["ready"]
    result = evaluate_application_rules(config, documents=docs, queries=[{"status": status}])
    assert not result["ready"]
    assert any(rule["rule_code"] == "APP_NO_OPEN_QUERY" and not rule["done"] for rule in result["items"])


def test_future_owned_sections_do_not_block_sales():
    config = {"required_sections": ["bureau", "bank_summary"], "required_documents": ["AADHAAR"],
              "application_stage": {"mandatory_sections": ["bureau", "bank_summary"],
                                    "tabs": [{"section_codes": ["bureau"], "required_at_stage": "Pre-Ops"},
                                             {"section_codes": ["bank_summary"], "required_at_stage": "Credit"}]}}
    assert evaluate_application_rules(config, documents=[{"category": "aadhaar"}])["ready"]

def test_mandatory_psr_photos_fail_closed():
    config = {"application_stage": {"mandatory_sections": ["psr"], "psr_photo_min_count": 3,
                 "psr_photo_max_count": 10, "psr_photo_required_types": ["house", "business", "selfie_with_customer"]}}
    sections = {"psr": {"completion_status": "COMPLETE"}}
    assert not evaluate_application_rules(config, sections=sections)["ready"]
    photos = [{"photo_type": name} for name in ["house", "business", "selfie_with_customer"]]
    assert evaluate_application_rules(config, sections=sections, photos=photos)["ready"]
