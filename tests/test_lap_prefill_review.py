from zipfile import ZipFile

import pytest

from scripts.review_lap_prefill import insurance_review, review_lap, write_review
from scripts.review_pl_word_sources import review_source


def source(tmp_path):
    path = tmp_path / "LAP_01_Sanction.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
        <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Tenor / repayment</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>[●] months; [●] EMIs of ₹[●] due on [●] monthly</w:t></w:r></w:p></w:tc></w:tr>
        <w:tr><w:tc><w:p><w:r><w:t>Loan amount / permitted end-use</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>₹[●] (Rupees [●] only)</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
        </w:body></w:document>""")
    return path


def test_lap_prefill_keeps_unknown_and_amount_words(tmp_path):
    path = source(tmp_path)
    html, inventory = review_lap(path, "LD-01", {"approved_credit": {
        "amount": "200000", "tenure_months": 24, "emi": "10000"}})
    assert "24 months; 24 EMIs of ₹10000 due on [●]" in html
    assert "₹200000 (Rupees [●] only)" in html
    assert inventory["doc_code"] == "ABFPL/LAP/LD-01"
    assert "data-source-review-only" in html
    assert sum(f["prefill_status"] == "AVAILABLE" for f in inventory["fields"]) == 4
    with pytest.raises(ValueError, match="different Word source"):
        review_source(path, "LD-01", {"doc_code": "ABFPL/PL/LD-01",
            "source_sha256": inventory["source_sha256"]}, product="LAP")


def test_insurance_uses_names_only_and_never_copies_sample_or_consent(tmp_path):
    form = tmp_path / "insurance.html"
    form.write_text('<input name="member_name" value="SAMPLE PERSON"><input name="data_consent" checked>'
                    '<input name="policy_number" value="SAMPLE POLICY"><input name="member_email">'
                    '<input name="member_gender" value="M"><input name="member_gender" value="F">')
    rows = {r["field"]: r for r in insurance_review(form, {"borrower": {"full_name": "Case & Person"}})}
    assert rows["member_name"]["value"] == "Case & Person"
    assert rows["data_consent"]["status"] == "MANUAL_EVIDENCE"
    assert rows["policy_number"]["status"] == "MISSING_CASE_VALUE"
    elected = insurance_review(form, {"insurance": {"master_policy_number": "TEST-POLICY"}})
    assert next(r for r in elected if r["field"] == "policy_number")["value"] == "TEST-POLICY"
    assert rows["member_email"]["status"] == "MISSING_CASE_VALUE"
    assert len(rows) == 5
    assert "SAMPLE" not in str(rows)


def test_review_output_is_private_and_summary_has_no_case_values(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    source(src)
    insurance = tmp_path / "insurance.html"
    insurance.write_text('<input name="member_name" value="Sample">')
    values = {"borrower": {"full_name": "<Case>"}, "approved_credit": {"amount": 500}}
    with pytest.raises(ValueError, match="private-documents"):
        write_review(src, insurance, tmp_path / "public", values)
    out = tmp_path / "private-documents" / "review"
    summary = write_review(src, insurance, out, values)
    assert "<Case>" not in str(summary)
    assert "&lt;Case&gt;" in (out / "insurance-field-review.html").read_text()
    with pytest.raises(ValueError, match="new private"):
        write_review(src, insurance, out, values)


def test_local_case_reader_requires_active_admin_product_and_locked_snapshot(monkeypatch):
    from app.modules.identity_org import public as identity
    from app.modules.los import public as los

    from scripts.review_lap_prefill import load_case

    monkeypatch.setenv("ENVIRONMENT", "development")
    calls = []
    monkeypatch.setattr(identity, "role_codes", lambda _: {"LMS_OPS"})
    monkeypatch.setattr(los, "load_document_context", lambda *args: calls.append(args))
    with pytest.raises(ValueError, match="administrator"):
        load_case(13, 7)
    assert calls == []
    monkeypatch.setattr(identity, "role_codes", lambda _: {"ADMIN"})
    monkeypatch.setattr(los, "load_document_context", lambda *_: {"product_code": "PERSONAL_EMPLOYEE"})
    with pytest.raises(ValueError, match="LAP application"):
        load_case(13, 7)
    monkeypatch.setattr(los, "load_document_context", lambda *_: {"product_code": "LAP_MORTGAGE"})
    with pytest.raises(ValueError, match="lock the fee"):
        load_case(13, 7)
    values = {"approved_credit": {"amount": 100000}}
    def context(*args):
        calls.append(args)
        return {"product_code": "LAP_MORTGAGE", "fee_breakup_locked": True, "template_values": values}
    monkeypatch.setattr(los, "load_document_context", context)
    assert load_case(13, 7) == values
    assert calls == [(13, 7)]
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="development or test"):
        load_case(13, 7)


def test_pl_review_prefills_only_case_values_and_leaves_future_data_blank(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    path = src / "01_PL_Sanction_Letter.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
        <w:tbl><w:tr><w:tc><w:p><w:r><w:t>EMI / number / due date</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>₹[●] / [●] EMIs / [●] day; first EMI [●]</w:t></w:r></w:p></w:tc></w:tr>
        <w:tr><w:tc><w:p><w:r><w:t>Borrower</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>[Name], [Address]; e-mail [●]; mobile [●]</w:t></w:r></w:p></w:tc></w:tr>
        </w:tbl></w:body></w:document>""")
    insurance = tmp_path / "insurance.html"
    insurance.write_text('<input name="member_name" value="Sample Person">')
    out = tmp_path / "private-documents" / "pl"
    summary = write_review(src, insurance, out, {"approved_credit": {"emi": 10000,
        "tenure_months": 24}, "borrower": {"full_name": "Test & Person"}}, product="PL", reference_page_count=72)
    assert summary["product"] == "PL"
    assert summary["reference_page_count"] == 72
    assert len(summary["missing_numbered_sections"]) == 12
    assert summary["main_agreement"].startswith("NOT_SUPPLIED")
    assert "₹10000 / 24 EMIs / [●] day; first EMI [●]" in (out / "LD-01.review.html").read_text(encoding="utf-8")
    assert "Test &amp; Person, [Address]; e-mail [●]; mobile [●]" in (out / "LD-01.review.html").read_text(encoding="utf-8")
    assert "borrower.current_address" in summary["missing_case_keys"]
    assert "borrower.full_name" not in summary["missing_case_keys"]
    assert "Sample Person" not in (out / "insurance-field-review.html").read_text(encoding="utf-8")


def test_insurance_layout_review_preserves_layout_and_removes_sample_defaults(tmp_path):
    from scripts.review_lap_prefill import insurance_layout_review

    form = tmp_path / "insurance.html"
    form.write_text("""<html><head><style>.sheet { width: 100%; }</style></head>
        <body><form class="sheet" action="https://example.invalid">
        <p>Sample Person</p><input name="member_name" value="Sample Person" onchange="evil()">
        <input name="data_consent" type="checkbox" checked>
        <input name="product" type="checkbox" value="sample" checked>
        <input name="member_gender" type="radio" value="male" checked>
        <input name="member_gender" type="radio" value="female"><label>Female</label>
        <input name="nominee_gender" value="Female">
        <textarea name="member_address">Sample Address</textarea>
        <img src="https://example.invalid/logo"/>
        <script>evil()</script><a href="https://example.invalid">Link</a>
        </form></body></html>""", encoding="utf-8")
    rows = insurance_review(form, {"borrower": {"full_name": "Case & Person", "gender": "female"}})
    rendered = insurance_layout_review(form, rows)
    assert 'class="sheet"' in rendered
    assert ".sheet { width: 100%; }" in rendered
    assert "Case &amp; Person" in rendered
    assert "<label>Female</label>" in rendered
    assert "Sample Person" not in rendered
    assert "Sample Address" not in rendered
    assert rendered.count(" checked") == 1
    assert "evil()" not in rendered
    assert "https://" not in rendered
    assert "data-source-review-only" in rendered
    assert "NOT FOR SIGNING" in rendered
