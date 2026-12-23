import base64
from io import BytesIO

import pytest
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.modules.documents.services.document_service import (
    merge_html_templates,
    missing_template_data,
)
from app.modules.documents.services.pdf_form import read_form
from app.modules.documents.services.workflow_configuration import (
    DocumentRule,
    personal_defaults,
    validate_rules,
)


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


def mixed_form_template():
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(20, 750, "Original wording")
    pdf.acroForm.textfield(name="customer", x=20, y=700, width=200, height=20)
    pdf.acroForm.checkbox(name="consent", x=20, y=650)
    pdf.acroForm.radio(name="choice", value="First", selected=True, x=20, y=600)
    pdf.acroForm.radio(name="choice", value="Second", selected=False, x=60, y=600)
    pdf.showPage()
    pdf.save()
    return {"doc_code": "INSURANCE", "title": "Insurance", "condition_json": {
        "template_format": "PDF_FORM", "pdf_base64": base64.b64encode(buffer.getvalue()).decode(),
        "pdf_field_map": {"customer": "borrower.full_name", "consent": None, "choice": "saved.choice"}}}


def test_mixed_form_flattens_saved_export_value_and_keeps_unmapped_consent_off():
    from app.modules.documents.services.document_service import _path
    from app.modules.documents.services.pdf_form import render_form
    template = mixed_form_template()
    result = render_form(template, {"borrower": {"full_name": "Sample Person"}, "saved": {"choice": "/Second"}}, _path)
    reader = PdfReader(BytesIO(result))
    assert not reader.get_fields()
    assert not reader.pages[0].get("/Annots")
    assert "Sample Person" in reader.pages[0].extract_text()
    resources = reader.pages[0]["/Resources"]["/XObject"]
    names = [name for name in resources if name.startswith("/Fm_LOSWidget")]
    assert len(names) == 4  # text, checkbox, two distinct radio appearances
    assert len({resources.raw_get(name).idnum for name in names}) == 4


def test_pdf_choice_requires_real_export_value():
    template = mixed_form_template()
    with pytest.raises(ValueError, match="Invalid saved choice"):
        merge_html_templates([template], {"borrower": {"full_name": "Sample"}, "saved": {"choice": "yes"}})


def test_pdf_signature_field_never_accepts_data_mapping():
    from pypdf import PdfWriter
    from pypdf.generic import NameObject
    template = form_template()
    writer = PdfWriter(clone_from=BytesIO(base64.b64decode(template["condition_json"]["pdf_base64"])))
    writer.pages[0]["/Annots"][0].get_object()[NameObject("/FT")] = NameObject("/Sig")
    output = BytesIO()
    writer.write(output)
    template["condition_json"]["pdf_base64"] = base64.b64encode(output.getvalue()).decode()
    with pytest.raises(ValueError, match="Signature fields must remain blank"):
        read_form(template)
    template["condition_json"]["pdf_field_map"]["customer"] = None
    result = merge_html_templates([template], {})
    assert not PdfReader(BytesIO(result["pdf"])).get_fields()


def test_kotak_known_misaligned_gender_and_consent_fields_are_manual(monkeypatch):
    from hashlib import sha256

    from app.modules.documents.services import pdf_form
    template = mixed_form_template()
    monkeypatch.setattr(pdf_form, "KOTAK_BLANK_SHA256", sha256(base64.b64decode(
        template["condition_json"]["pdf_base64"])).hexdigest())
    monkeypatch.setattr(pdf_form, "KOTAK_MANUAL_FIELDS", {"consent", "choice"})
    with pytest.raises(ValueError, match="manual completion"):
        read_form(template)
    template["condition_json"]["pdf_field_map"]["choice"] = None
    read_form(template)
