from io import BytesIO

from reportlab.pdfgen import canvas

from app.modules.documents.services.document_service import (
    add_mock_signature_stamps,
    merge_html_templates,
    validate_document_pack,
)


def _context():
    return {
        "application": {"application_number": "APP-1", "full_name": "Borrower", "pan": "ABCDE1234F", "current_address": "Nellore"},
        "approved_credit": {"amount": "100000", "tenure_months": 12, "emi": "8791.59", "annual_interest_rate": "10"},
        "locked_fee_breakup": {"total_fees": "0", "net_disbursal": "100000", "gross_sanctioned_amount": "100000"},
        "approved_fee_breakup": {"total_fees": "0", "net_disbursal": "100000", "gross_sanctioned_amount": "100000"},
        "fee_breakup_locked": True,
        "schedule": {"apr_pct": "10.5", "emi": "8791.59", "tenure_months": 12, "total_repayment": "105499.08",
                     "schedule": [{"payment": "105499.08"}]},
        "kyc": {"full_name": "Borrower", "pan": "ABCDE1234F", "current_address": "Nellore"},
        "product": {"rate_min_pa": "8", "rate_max_pa": "24"},
        "template_values": {"borrower.full_name": "Borrower"},
    }


def test_pack_validator_accepts_approved_source_snapshots():
    templates = [{"doc_code": "LD-01", "approval_status": "APPROVED", "html_body": "Hello {{borrower.full_name}}",
                  "required_fields": ["borrower.full_name"]}]
    assert validate_document_pack(_context(), templates) == []


def test_pack_validator_resolves_nested_and_collected_dynamic_fields():
    context = _context()
    context["template_values"]["credit.review_reference"] = "CR-2026-17"
    templates = [{"doc_code": "LD-01", "approval_status": "APPROVED",
        "html_body": "{{borrower.full_name}} · {{credit.review_reference}}",
        "required_fields": ["borrower.full_name", "credit.review_reference"]}]
    assert validate_document_pack(context, templates) == []
    context["template_values"]["credit.review_reference"] = ""
    failures = validate_document_pack(context, templates)
    assert any(item["code"] == "MANDATORY_FIELD_BLANK" and item["field"] == "credit.review_reference" for item in failures)


def test_agreement_template_can_render_application_nominee_fields():
    context = _context()
    values = {"nominee": {"name": "Sita Devi", "relationship": "Parent", "mobile": "9876543210"},
        "insurance": {"nominee": {"name": "Sita Devi"}}}
    rendered_html = []
    result = merge_html_templates([{"id": 2, "doc_code": "LD-01", "title": "Agreement",
        "html_body": "{{nominee.name}} · {{nominee.relationship}} · {{insurance.nominee.name}}"}], values,
        pdf_renderer=lambda html: rendered_html.append(html) or _one_page_pdf())
    assert result["page_count"] == 1
    assert rendered_html and "Sita Devi" in rendered_html[0] and "Parent" in rendered_html[0]


def test_pack_validator_lists_all_relevant_failures():
    context = _context()
    context["approved_credit"]["annual_interest_rate"] = "30"
    context["approved_credit"]["amount"] = "90000"
    context["fee_breakup_locked"] = False
    context["approved_fee_breakup"]["total_fees"] = "100"
    context["schedule"]["apr_pct"] = "9"
    context["schedule"]["total_repayment"] = "1"
    context["kyc"]["pan"] = ""
    context["guarantor_required"] = True
    failures = validate_document_pack(context, [{"doc_code": "LD-01", "approval_status": "DRAFT",
        "html_body": "{{missing.field}}", "required_fields": ["blank.required"]}])
    codes = {item["code"] for item in failures}
    assert {"TEMPLATE_NOT_APPROVED", "PLACEHOLDER_UNRESOLVED", "MANDATORY_FIELD_BLANK", "APR_BELOW_NOMINAL",
            "RATE_OUTSIDE_CORRIDOR", "SCHEDULE_TOTAL_MISMATCH", "APPROVED_TERM_MISMATCH",
            "FEE_BREAKUP_NOT_LOCKED", "FEE_BREAKUP_MISMATCH", "KYC_FIELD_MISSING", "GUARANTOR_REQUIRED"}.issubset(codes)


def test_pack_pdf_has_bookmark_footer_and_sha():
    def renderer(html):
        output = BytesIO(); pdf = canvas.Canvas(output); pdf.drawString(30, 750, "rendered"); pdf.save(); return output.getvalue()
    result = merge_html_templates([{"id": 1, "doc_code": "LD-01", "title": "Sanction", "html_body": "{{borrower.full_name}}"}],
        {"borrower": {"full_name": "Borrower"}}, pdf_renderer=renderer)
    from pypdf import PdfReader
    reader = PdfReader(BytesIO(result["pdf"]))
    assert result["page_count"] == len(reader.pages) == 1
    assert len(result["sha256"]) == 64
    assert result["sections"][0]["doc_code"] == "LD-01"
    assert reader.outline


def test_mock_signature_stamps_preserve_valid_pdf_and_hash():
    source = merge_html_templates([{"id": 1, "doc_code": "LD-01", "title": "Sanction", "html_body": "Text"}],
        {}, pdf_renderer=lambda _: _one_page_pdf())
    result = add_mock_signature_stamps(source["pdf"], [{"name": "Borrower", "method": "AADHAAR_OTP"}], "2026-12-12T00:00:00Z")
    from pypdf import PdfReader
    assert len(PdfReader(BytesIO(result["pdf"])).pages) == 1
    assert len(result["sha256"]) == 64


def _one_page_pdf():
    output = BytesIO(); pdf = canvas.Canvas(output); pdf.drawString(30, 750, "source"); pdf.save(); return output.getvalue()


def test_windows_missing_native_dll_selects_chromium(monkeypatch):
    import builtins

    from app.modules.documents.services import document_service as svc
    original = builtins.__import__
    def without_native_pdf(name, *args, **kwargs):
        if name == "weasyprint":
            raise OSError("cannot load library libgobject-2.0-0")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", without_native_pdf)
    monkeypatch.setattr(svc.sys, "platform", "win32")
    monkeypatch.delenv("DOCUMENT_PDF_RENDERER", raising=False)
    assert svc.select_pdf_renderer() is svc.chromium_pdf


def test_chromium_renderer_fails_cleanly_without_browser(monkeypatch):
    import pytest

    from app.modules.documents.services import document_service as svc
    monkeypatch.setattr(svc.shutil, "which", lambda _: None)
    with pytest.raises(svc.PDFRendererUnavailable, match="PDF renderer unavailable"):
        svc.chromium_pdf("<html>test</html>")


def test_repayment_table_renders_calculated_rows_and_escapes_other_fields():
    from app.modules.documents.services.document_service import missing_template_data
    from app.modules.product_policy.services.policy_engine import calculate_emi_schedule
    schedule = calculate_emi_schedule("200000", "20", 48)
    schedule["tenure_months"] = 48
    values = {"schedule": schedule, "schedule.repayment_table": "<script>bad</script>",
              "borrower": {"full_name": "<img src=x>"}}
    template = {"id": 1, "doc_code": "TEST", "title": "Test review",
                "html_body": "<p>{{borrower.full_name}}</p>{{schedule.repayment_table}}"}
    seen = []
    assert missing_template_data(template, values) == []
    merge_html_templates([template], values, pdf_renderer=lambda html: seen.append(html) or _one_page_pdf())
    assert seen[0].count("<tr>") == 49
    assert "Not fixed" in seen[0] and schedule["schedule"][-1]["payment"] in seen[0]
    assert "&lt;img src=x&gt;" in seen[0] and "<script>" not in seen[0]
    from pypdf import PdfReader
    result = merge_html_templates([template], values)
    reader = PdfReader(BytesIO(result["pdf"]))
    assert len(reader.pages) >= 2
    assert "Closing principal" in "\n".join(page.extract_text() for page in reader.pages)


def test_repayment_table_rejects_invalid_or_incomplete_calculator_rows():
    from app.modules.documents.services.document_service import repayment_schedule_table
    row = {"period": 1, "principal": "100", "interest": "1", "payment": "101", "balance": "0"}
    assert repayment_schedule_table({"schedule": {"schedule": [row], "tenure_months": 2}}) is None
    assert repayment_schedule_table({"schedule": {"schedule": [row | {"principal": "NaN"}]}}) is None
    assert repayment_schedule_table({"schedule": {"schedule": [row | {"period": 2}]}}) is None
    assert repayment_schedule_table({"schedule": {"schedule": [row | {"due_date": "not-a-date"}]}}) is None
    assert repayment_schedule_table({"schedule": {"schedule": [row | {"due_date": "2027-02-01"}, row | {"period": 2}]}}) is None
    assert "2027-02-01" in repayment_schedule_table({"schedule": {"schedule": [row | {"due_date": "2027-02-01"}]}})
    assert repayment_schedule_table({"schedule.repayment_table": "<table>untrusted</table>"}) is None


def test_pack_validator_recognizes_identified_guarantors_from_current_party_list():
    context = _context() | {"guarantor_required": True, "guarantors": [
        {"party_id": "G1", "full_name": "Test Guarantor"}]}
    template = {"doc_code": "TEST", "approval_status": "APPROVED", "html_body": "Test"}
    assert validate_document_pack(context, [template]) == []
    context["guarantors"] = [{"full_name": "Unidentified"}]
    assert any(item["code"] == "GUARANTOR_REQUIRED" for item in validate_document_pack(context, [template]))
