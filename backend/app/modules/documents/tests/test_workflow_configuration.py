import base64
from io import BytesIO
import pytest
from pypdf import PdfReader
from reportlab.pdfgen import canvas
from app.modules.documents.services.document_service import merge_html_templates, missing_template_data
from app.modules.documents.services.pdf_form import read_form
from app.modules.documents.services.workflow_configuration import personal_defaults, validate_rules, DocumentRule


def form_template():
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(20, 750, "Existing wording")
    pdf.acroForm.textfield(name="customer", x=20, y=700, width=200, height=20)
    pdf.showPage()
    pdf.save()
    return {"doc_code": "INSURANCE", "title": "Insurance", "condition_json": {
        "template_format": "PDF_FORM", "pdf_base64": base64.b64encode(buffer.getvalue()).decode(),
        "pdf_field_map": {"customer": "borrower.full_name"}}}


def test_fill_flatten_without_footer():
    template = form_template()
    result = merge_html_templates([template], {"borrower": {"full_name": "Sample Person"}})
    reader = PdfReader(BytesIO(result["pdf"]))
    assert not reader.get_fields()
    assert not reader.pages[0].get("/Annots")
    content = reader.pages[0].extract_text()
    assert "Existing wording" in content
    assert "Sample Person" in content
    assert "Page 1 of 1" not in content
    assert "INSURANCE" not in content


def test_form_missing_mapping_and_data():
    template = form_template()
    assert missing_template_data(template, {"borrower": {"full_name": " "}}) == ["borrower.full_name"]
    with pytest.raises(ValueError, match="Missing data"):
        merge_html_templates([template], {})
    template["condition_json"]["pdf_field_map"] = {"wrong": "borrower.full_name"}
    with pytest.raises(ValueError, match="Map every"):
        read_form(template)


def test_defaults_do_not_create_standalone_sanction_and_are_not_approved():
    rules = personal_defaults()
    sanction = [r for r in rules if r["generation_stage"] == "SANCTION"]
    assert [r["name"] for r in sanction] == ["Key Facts Statement (KFS)", "Insurance form"]
    assert not sanction[0]["estamp"]
    assert sanction[1]["condition"] == "INSURANCE_OPTED"
    assert all(r["template_id"] is None for r in rules)
    assert all(r["signing_method"] == "NONE" for r in rules if r["generation_stage"] == "POST_DISBURSAL")
    with pytest.raises(ValueError, match="Select an approved template"):
        validate_rules(rules, {}, "PERSONAL_EMPLOYEE", "EN")


def test_duplicate_codes_and_invalid_order_blocked():
    rule = personal_defaults()[0]
    rule["template_id"] = 1
    approved = {1: {"approval_status": "APPROVED", "product_code": "*", "language": "EN", "doc_code": "KFS", "html_body": "<p>KFS</p>"}}
    validate_rules([rule], approved, "PERSONAL_EMPLOYEE", "EN")
    with pytest.raises(ValueError, match="only be configured once"):
        validate_rules([rule, rule], approved, "PERSONAL_EMPLOYEE", "EN")
    with pytest.raises(ValueError, match="Verification cannot precede generation"):
        DocumentRule(**dict(rule, verification_stage="APPLICATION"))
