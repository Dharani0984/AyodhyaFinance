from io import BytesIO

import pytest
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.modules.documents.services.consolidated_sanction import (
    AGREEMENT_CODES,
    GUARANTEE_CODE,
    INSURANCE_CODE,
    KFS_CODE,
    PRODUCT,
    fixed_pack_sections,
    render_fixed_pack,
)
from app.modules.documents.tests.test_document_service import _context


def fixture():
    context = _context() | {"product_code": PRODUCT, "insurance_offered": True, "insurance_election": "OPT_OUT"}
    rows = [{"id": i, "doc_code": code, "title": code, "version": 1, "approval_status": "APPROVED",
                 "product_code": PRODUCT, "language": "EN", "stage": "PRE_DISBURSAL",
                 "customer_facing": True, "include_in_pack": True, "html_body": "{{borrower.full_name}}",
                 "condition_json": {"insurer_replica_approved": True}}
            for i, code in enumerate((*AGREEMENT_CODES, GUARANTEE_CODE, INSURANCE_CODE), 1)]
    rows[-2]["html_body"] = "{{guarantor.full_name}}"
    return context, rows


def test_fixed_pack_without_insurance_or_guarantor():
    context, rows = fixture()
    slots = fixed_pack_sections(context, rows, "EN")
    assert list(slots) == ["agreement"]
    assert [r["doc_code"] for r, _ in slots["agreement"]] == list(AGREEMENT_CODES)


def test_fixed_pack_with_insurance_multiple_guarantors_and_separate_kfs():
    context, rows = fixture()
    context.update(insurance_election="OPT_IN", guarantor_required=True, guarantors=[
        {"party_id": "G1", "full_name": "Synthetic Guarantee A"},
        {"party_id": "G2", "full_name": "Synthetic Guarantee B"}])
    rendered = []
    def renderer(html):
        rendered.append(html)
        buf = BytesIO()
        pdf = canvas.Canvas(buf)
        pdf.drawString(50, 700, "Synthetic test section")
        pdf.save()
        return buf.getvalue()
    result = render_fixed_pack(context, rows, "EN", separate_kfs=True, pdf_renderer=renderer)
    assert set(result) == {"agreement", "insurance", "kfs"}
    assert len([section for section in result["agreement"]["sections"] if section["doc_code"] == GUARANTEE_CODE]) == 2
    assert KFS_CODE not in [section["doc_code"] for section in result["agreement"]["sections"]]
    assert sum("Synthetic Guarantee A" in html for html in rendered) == 1
    assert sum("Synthetic Guarantee B" in html for html in rendered) == 1
    assert len(PdfReader(BytesIO(result["agreement"]["pdf"])).pages) == 7
    assert len(result["agreement"]["sha256"]) == 64


@pytest.mark.parametrize("defect,match", [
    ("approval", "Approve reusable"), ("election", "insurance choice"),
    ("replica", "insurer approval"), ("data", "unresolved fields"), ("disabled", "not enabled")])
def test_fixed_pack_blocks_missing_approval_or_data(defect, match):
    context, rows = fixture()
    if defect == "approval":
        rows[0]["approval_status"] = "DRAFT"
    if defect == "election":
        context["insurance_election"] = None
    if defect == "replica":
        context["insurance_election"] = "OPT_IN"
        rows[-1]["condition_json"] = {}
    if defect == "data":
        rows[0]["html_body"] = "{{missing.value}}"
    if defect == "disabled":
        rows[0]["include_in_pack"] = False
    with pytest.raises(ValueError, match=match):
        fixed_pack_sections(context, rows, "EN")



def test_disabled_latest_section_does_not_fall_back_to_old_content():
    context, rows = fixture()
    rows.append(dict(rows[0], id=99, version=2, condition_json={"active": False}))
    with pytest.raises(ValueError, match="not enabled"):
        fixed_pack_sections(context, rows, "EN")


def test_fixed_pack_rejects_review_source_even_if_marked_approved():
    context, rows = fixture()
    rows[0]["html_body"] = '<section data-source-review-only="true">Source review</section>'
    with pytest.raises(ValueError, match="review-only"):
        fixed_pack_sections(context, rows, "EN")
    from app.modules.documents.services.document_service import merge_html_templates
    with pytest.raises(ValueError, match="review-only"):
        merge_html_templates(rows, {})
