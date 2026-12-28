import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

from scripts.review_pl_word_sources import review_source

NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def _source(path, body):
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{NS}"><w:body>{body}</w:body></w:document>')
    return path


def test_review_preserves_merged_cells_and_occurrence_identity(tmp_path):
    p = _source(tmp_path / "02_KFS.docx", """
    <w:p><w:r><w:t>Amount [●] and fee [●]</w:t></w:r></w:p>
    <w:p><w:r><w:rPr><w:b/></w:rPr><w:t>[Borrower</w:t></w:r>
    <w:r><w:t xml:space="preserve"> Name]</w:t></w:r></w:p>
    <w:tbl><w:tblGrid><w:gridCol w:w="100"/><w:gridCol w:w="100"/></w:tblGrid>
      <w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/><w:vMerge w:val="restart"/></w:tcPr>
      <w:p><w:r><w:t>Terms &amp; charges</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/><w:vMerge/></w:tcPr><w:p/></w:tc></w:tr>
    </w:tbl>""")
    html, report = review_source(p, "LD-02")
    assert "data-source-review-only" in html and "NOT FOR SIGNING" in html
    assert 'colspan="2" rowspan="2"' in html
    assert html.count("Terms &amp; charges") == 1
    assert len(report["fields"]) == 3
    assert len({f["ref"] for f in report["fields"]}) == 3
    assert [f["candidate_data_key"] for f in report["fields"]] == [None, None, "borrower.full_name"]
    assert all(f["status"] == "REVIEW_REQUIRED" for f in report["fields"])
    assert "font-weight:bold" in html and "{{borrower" not in html
    assert len(report["source_sha256"]) == 64


def test_cli_reports_missing_main_agreement_and_refuses_overwrite(tmp_path):
    src = tmp_path / "source"
    src.mkdir()
    _source(src / "01_Sanction.docx", '<w:p><w:r><w:t>Amount [●]</w:t></w:r></w:p>')
    _source(src / "Personal Loan DECLARATIONS.docx", '<w:p/>')
    out = tmp_path / "review"
    script = Path(__file__).resolve().parents[1] / "scripts/review_pl_word_sources.py"
    command = [sys.executable, str(script), str(src), str(out)]
    assert subprocess.run(command, capture_output=True, check=False).returncode == 0
    summary = json.loads((out / "review-summary.json").read_text())
    assert "LD-14" in summary["missing_agreement_sections"]
    assert summary["unclassified_files"] == ["Personal Loan DECLARATIONS.docx"]
    assert (out / "LD-01.review.html").exists()
    assert subprocess.run(command, capture_output=True, check=False).returncode != 0


def test_row_suggestion_is_contextual_and_does_not_bind_amount_in_words(tmp_path):
    p = _source(tmp_path / "01_Sanction.docx", """
    <w:tbl><w:tr>
      <w:tc><w:p><w:r><w:t>Facility / sanctioned amount</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>₹[●] (Rupees [●] only)</w:t></w:r></w:p></w:tc>
    </w:tr><w:tr>
      <w:tc><w:p><w:r><w:t>Other upfront charges</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>₹[●]</w:t></w:r></w:p></w:tc>
    </w:tr></w:tbl>""")
    _, report = review_source(p, "LD-01")
    assert [f["candidate_data_key"] for f in report["fields"]] == [
        "approved_credit.amount", None, None]


def test_explicit_source_bound_binding_replaces_split_run_but_stays_review_only(tmp_path):
    import pytest
    p = _source(tmp_path / "01_Sanction.docx", """
    <w:p><w:r><w:t>Loan [</w:t></w:r><w:r><w:t>●] and [●]</w:t></w:r></w:p>""")
    _, report = review_source(p, "LD-01")
    ref = report["fields"][0]["ref"]
    mapping = {"doc_code": report["doc_code"], "source_sha256": report["source_sha256"],
               "bindings": {ref: {"data_key": "approved_credit.amount", "source_text": "[●]"}}}
    html, updated = review_source(p, "LD-01", mapping)
    assert "Loan {{approved_credit.amount}} and [●]" in html
    assert updated["fields"][0]["status"] == "MAPPED_FOR_REVIEW"
    assert updated["fields"][1]["status"] == "REVIEW_REQUIRED"
    assert "data-source-review-only" in html
    with pytest.raises(ValueError, match="different Word source"):
        review_source(p, "LD-01", mapping | {"source_sha256": "0" * 64})
    with pytest.raises(ValueError, match="changed"):
        review_source(p, "LD-01", mapping | {"bindings": {ref: {"data_key": "approved_credit.amount", "source_text": "[Other]"}}})
