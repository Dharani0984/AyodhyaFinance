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


def test_document_checklist_projects_sales_rules_and_review_status_separately():
    from app.shared.rule_registry import application_document_requirements
    config = {"required_documents": ["aadhaar_kyc", "salary_slips_3m", "pan"]}
    checklist = [
        {"document_code": "AADHAAR", "name": "Aadhaar", "mandatory": True},
        {"document_code": "salary_slips", "name": "Salary slips", "mandatory": True},
        {"document_code": "photograph", "name": "Photo", "mandatory": False},
    ]
    documents = [
        {"category": "aadhaar", "review_status": "PENDING"},
        {"category": "AADHAAR", "review_status": "PENDING"},
        {"category": "salary_slips", "review_status": "REJECTED"},
    ]
    readiness = evaluate_application_rules(config, documents=documents)
    result = {item["code"]: item for item in application_document_requirements(checklist, readiness, documents)}
    assert result["aadhaar"]["uploaded"] and result["aadhaar"]["upload_count"] == 2
    assert result["aadhaar"]["review_status"] == "PENDING"
    assert not result["salary_slips"]["uploaded"] and result["salary_slips"]["review_status"] == "REJECTED"
    assert result["pan"]["mandatory"] and result["pan"]["upload_code"] is None
    assert not result["photograph"]["mandatory"]
    assert not readiness["ready"]
    documents += [{"category": "salary_slips", "review_status": "PENDING"},
                  {"category": "pan", "review_status": "VERIFIED"}]
    readiness = evaluate_application_rules(config, documents=documents)
    result = application_document_requirements(checklist, readiness, documents)
    assert readiness["ready"] and all(item["uploaded"] for item in result if item["mandatory"])


def test_document_checklist_explains_pending_mapped_versions_without_authorizing_upload():
    from app.shared.rule_registry import application_document_requirements
    configuration = {"required_documents": ["aadhaar_kyc", "pan", "borrower_photo"]}
    approved = [{"document_code": "AADHAAR", "name": "Aadhaar", "allowed_formats": ["pdf"], "max_size_mb": 10}]
    mapped = [{"document_code": "PAN", "name": "PAN", "configuration_reason": "Awaiting document master approval"}]
    readiness = evaluate_application_rules(configuration)
    result = {item["code"]: item for item in application_document_requirements(approved, readiness, [], mapped)}
    assert result["aadhaar"]["upload_code"] == "AADHAAR"
    assert result["pan"]["mandatory"] and result["pan"]["upload_code"] is None
    assert result["pan"]["configuration_reason"] == "Awaiting document master approval"
    assert result["photograph"]["configuration_reason"] == "Not mapped to the active approved product version"
