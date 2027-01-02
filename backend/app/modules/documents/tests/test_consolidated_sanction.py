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


def test_signer_plan_includes_every_party_and_does_not_guess_insurance():
    from app.modules.documents.services.consolidated_sanction import fixed_signer_plan
    context, rows = fixture()
    context.update(insurance_election="OPT_IN", co_applicants=[
        {"party_id": "C1", "full_name": "Co A"}, {"party_id": "C2", "full_name": "Co B"}],
        guarantors=[{"party_id": "G1", "full_name": "Guarantor A"},
                    {"party_id": "G2", "full_name": "Guarantor B"}],
        signers=[{"role": "company", "name": "Authorized Officer"}])
    slots = fixed_pack_sections(context, rows, "EN", separate_kfs=True)
    signers, blockers = fixed_signer_plan(context, slots)
    assert [item["name"] for item in signers["agreement"]] == [
        "Borrower", "Co A", "Co B", "Guarantor A", "Guarantor B", "Authorized Officer"]
    assert [item["name"] for item in signers["kfs"]] == ["Borrower", "Co A", "Co B"]
    assert [item["name"] for item in signers["insurance"]] == ["Borrower"]
    assert len(blockers) == 1 and "joint-life" in blockers[0]


def test_signer_plan_rejects_unidentified_legacy_and_duplicate_parties():
    from app.modules.documents.services.consolidated_sanction import fixed_signer_plan
    context, _ = fixture()
    context.update(guarantor={"full_name": "Legacy Guarantor"}, co_applicants=[
        {"party_id": "C1", "full_name": "Co A"}, {"party_id": "C1", "full_name": "Co B"}])
    signers, blockers = fixed_signer_plan(context, {"agreement": []})
    assert len(signers["agreement"]) == 2
    assert len(blockers) == 3
    assert any("Company" in message for message in blockers)


def test_preview_marks_every_page_and_returns_new_hash():
    from hashlib import sha256

    from app.modules.documents.services.consolidated_sanction import mark_review_pdf
    buf = BytesIO()
    pdf = canvas.Canvas(buf)
    for _ in range(2):
        pdf.drawString(50, 700, "Synthetic agreement")
        pdf.showPage()
    pdf.save()
    old = buf.getvalue()
    result = mark_review_pdf({"pdf": old, "sha256": sha256(old).hexdigest(), "page_count": 2})
    assert result["sha256"] == sha256(result["pdf"]).hexdigest() != sha256(old).hexdigest()
    assert result["page_count"] == 2
    assert all("REVIEW ONLY" in page.extract_text() for page in PdfReader(BytesIO(result["pdf"])).pages)


@pytest.mark.parametrize("kind,value,expected", [("FLAT", "0", "0.00"),
    ("PERCENT_OF_SANCTION", "0.5", "500.00"), ("FLAT", "-1", None),
    ("FLAT", "NaN", None), ("UNKNOWN", "1", None)])
def test_consolidated_stamp_rule_uses_approved_master(monkeypatch, kind, value, expected):
    from datetime import date

    from sqlalchemy import (
        JSON,
        Column,
        Date,
        Integer,
        MetaData,
        Numeric,
        String,
        Table,
        create_engine,
    )

    from app.modules.documents.public import consolidated_stamp_rule
    from app.shared import db
    engine = create_engine("sqlite://")
    metadata = MetaData()
    rules = Table("stamp_rules", metadata, Column("id", Integer, primary_key=True),
        Column("state_code", String), Column("document_type", String), Column("approval_status", String),
        Column("version", Integer), Column("effective_from", Date), Column("effective_to", Date),
        Column("rule_json", JSON), Column("cap_amount", Numeric))
    metadata.create_all(engine)
    monkeypatch.setattr(db, "database", lambda service: engine)
    monkeypatch.setattr(db, "table", lambda service, name: rules)
    context = fixture()[0] | {"execution_state": "TS"}
    with engine.begin() as conn:
        conn.execute(rules.insert(), [
            {"id": 1, "state_code": "TS", "document_type": "AGREEMENT", "approval_status": "APPROVED",
             "version": 1, "effective_from": date(2020, 1, 1), "effective_to": None, "cap_amount": None,
             "rule_json": {"calculation": kind, "amount": value, "rate_pct": value}},
            {"id": 2, "state_code": "TS", "document_type": "AGREEMENT", "approval_status": "DRAFT",
             "version": 2, "effective_from": date(2020, 1, 1), "effective_to": None, "cap_amount": None,
             "rule_json": {"calculation": "FLAT", "amount": "99"}}])
    if expected is None:
        with pytest.raises(ValueError, match="Correct"):
            consolidated_stamp_rule(context, "AGREEMENT")
    else:
        result = consolidated_stamp_rule(context, "AGREEMENT")
        assert result["id"] == 1 and result["amount"] == expected
        assert result["required"] is (expected != "0.00")
    with pytest.raises(ValueError, match="active approved"):
        consolidated_stamp_rule(context, "KFS")


def test_readiness_keeps_renderable_review_separate_from_signing(monkeypatch):
    from app.modules.documents import public
    context, rows = fixture()
    sections = fixed_pack_sections(context, rows, "EN")
    monkeypatch.setattr(public, "prepare_consolidated_sanction", lambda *args, **kwargs: (context, sections))
    def missing(*args):
        raise ValueError("No approved stamp rule")
    monkeypatch.setattr(public, "consolidated_stamp_rule", missing)
    result = public.consolidated_sanction_readiness(context, "EN")
    assert result["ready"] and not result["signing_requirements_complete"]
    assert "No approved stamp rule" in result["execution_blockers"]
    assert result["slots"][0]["signers"][0]["key"] == "borrower"
    assert result["slots"][0]["stamp_rule"] is None


def test_insurer_review_is_not_rewritten(monkeypatch):
    from app.modules.documents import public
    from app.modules.documents.services import consolidated_sanction
    context, rows = fixture()
    context.update(insurance_election="OPT_IN")
    slots = fixed_pack_sections(context, rows, "EN")
    monkeypatch.setattr(public, "prepare_consolidated_sanction", lambda *args, **kwargs: (context, slots))
    payload = {"pdf": b"insurer original form bytes", "sha256": "hash", "page_count": 4}
    monkeypatch.setattr(consolidated_sanction, "render_pack_slot", lambda *args, **kwargs: payload)
    assert public.consolidated_sanction_preview(context, "EN", "insurance") is payload


def test_issue_renderer_returns_unmarked_originals_and_exact_signer_plan(monkeypatch):
    from app.modules.documents import public
    from app.modules.documents.services import consolidated_sanction

    context, rows = fixture()
    context["signers"] = [{"role": "company", "name": "Authorized Test Signer"}]
    context["source_hashes"] = {"case_data_revision": 9}
    sections = fixed_pack_sections(context, rows, "EN")
    monkeypatch.setattr(public, "prepare_consolidated_sanction", lambda *a, **kw: (context, sections))
    monkeypatch.setattr(public, "consolidated_stamp_rule", lambda *a: {"id": 1, "required": False})
    original_render = consolidated_sanction.render_pack_slot
    def renderer(html):
        buf = BytesIO()
        pdf = canvas.Canvas(buf)
        pdf.drawString(50, 700, "Synthetic approved section")
        pdf.save()
        return buf.getvalue()
    monkeypatch.setattr(consolidated_sanction, "render_pack_slot",
        lambda ctx, slot, items: original_render(ctx, slot, items, pdf_renderer=renderer))
    result = public.render_consolidated_sanction_for_issue(context, "EN")
    assert result["revision"] == 9
    doc = result["documents"][0]
    assert [p["key"] for p in doc["signers"]] == ["borrower", "company"]
    assert [s["doc_code"] for s in doc["sections"]] == list(AGREEMENT_CODES)
    assert all("REVIEW ONLY" not in page.extract_text() for page in PdfReader(BytesIO(doc["pdf"])).pages)
    context["signers"] = []
    with pytest.raises(ValueError, match="Company"):
        public.render_consolidated_sanction_for_issue(context, "EN")


def test_release_owned_formats_use_fixed_slots_and_reject_tampered_content(tmp_path):
    import json
    from hashlib import sha256

    from app.modules.documents.services.fixed_sanction_formats import (
        load_release_formats,
    )

    root = tmp_path / "formats"
    assert load_release_formats("EN", root) is None
    directory = root / "EN"
    directory.mkdir(parents=True)
    entries = []
    for index, code in enumerate(AGREEMENT_CODES):
        name = f"section-{index}.html"
        payload = b"<p>{{borrower.full_name}}</p>"
        (directory / name).write_bytes(payload)
        entries.append({"code": code, "file": name, "sha256": sha256(payload).hexdigest(),
                        "title": code, "required_fields": ["borrower.full_name"]})
    (directory / "manifest.json").write_text(json.dumps({"version": 1,
        "approval_reference": "SYNTHETIC TEST ONLY", "sections": entries}), encoding="utf-8")
    context, _ = fixture()
    rows = load_release_formats("EN", root)
    assert len(rows) == len(AGREEMENT_CODES)
    assert all(row["id"].startswith("fixed:") for row in rows)
    assert list(fixed_pack_sections(context, rows, "EN")) == ["agreement"]
    with pytest.raises(ValueError, match="format release"):
        load_release_formats("TE", root)
    (directory / entries[0]["file"]).write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="format release"):
        load_release_formats("EN", root)


def test_prepare_consolidated_release_does_not_read_template_master(monkeypatch):
    from unittest.mock import MagicMock

    from sqlalchemy import column, table

    from app.modules.documents import public
    from app.modules.documents.services import fixed_sanction_formats
    from app.shared import db

    context, rows = fixture()
    context["application"]["id"] = 13
    monkeypatch.setattr(fixed_sanction_formats, "load_release_formats", lambda language: rows)
    connection = MagicMock()
    connection.execute.return_value.all.return_value = []
    engine = MagicMock()
    engine.connect.return_value.__enter__.return_value = connection
    monkeypatch.setattr(db, "database", lambda module: engine)
    reads = []

    def get_table(module, name):
        reads.append(name)
        assert name == "application_template_values"
        return table(name, column("application_id"), column("source"), column("values_json"))

    monkeypatch.setattr(db, "table", get_table)
    _, slots = public.prepare_consolidated_sanction(context, "EN")
    assert list(slots) == ["agreement"]
    assert reads == ["application_template_values"]


def test_fixed_generation_requires_release_without_template_master_fallback(monkeypatch):
    from app.modules.documents import public
    from app.modules.documents.services import fixed_sanction_formats
    from app.shared import db

    context, _ = fixture()
    monkeypatch.setattr(fixed_sanction_formats, "load_release_formats", lambda language: None)

    def unexpected(*args):
        pytest.fail("Missing approved release must not read obsolete templates or case data.")

    monkeypatch.setattr(db, "database", unexpected)
    monkeypatch.setattr(db, "table", unexpected)
    context.update(insurance_election="OPT_IN", guarantor_required=True)
    with pytest.raises(ValueError, match="final company-approved") as error:
        public.prepare_consolidated_sanction(context, "EN")
    assert INSURANCE_CODE in str(error.value)
    assert GUARANTEE_CODE in str(error.value)
    assert AGREEMENT_CODES[-1] in str(error.value)


def test_pack_reports_missing_data_across_sections():
    context, rows = fixture()
    rows[0]["html_body"] = "{{borrower.unknown_address}}"
    rows[2]["html_body"] = "{{loan.unknown_term}}"
    with pytest.raises(ValueError) as error:
        fixed_pack_sections(context, rows, "EN")
    message = str(error.value)
    assert "borrower.unknown_address" in message
    assert "loan.unknown_term" in message
    assert AGREEMENT_CODES[0] in message and AGREEMENT_CODES[2] in message


def test_release_preflight_reports_all_defects_without_issuing(tmp_path, capsys):
    import json
    from hashlib import sha256

    from app.modules.documents.services.fixed_sanction_formats import (
        load_release_formats,
    )
    from scripts.check_sanction_formats import main

    root = tmp_path / "formats"
    args = ["--root", str(root), "--insurance", "--guarantor"]
    assert main(args) == 2
    assert "LD-14: Missing approved source" in capsys.readouterr().out
    directory = root / "EN"
    directory.mkdir(parents=True)
    content = b'<p data-source-review-only="">Review</p>'
    (directory / "review.html").write_bytes(content)
    entries = [
        {"code": AGREEMENT_CODES[0], "file": "missing.html", "sha256": "no-file", "title": "Missing", "required_fields": []},
        {"code": AGREEMENT_CODES[1], "file": "review.html", "sha256": sha256(content).hexdigest(),
         "title": "Review only", "required_fields": []},
    ]
    manifest = directory / "manifest.json"
    def write():
        manifest.write_text(json.dumps({"version": 1, "approval_reference": "SYNTHETIC TEST", "sections": entries}),
                            encoding="utf-8")
    write()
    with pytest.raises(ValueError) as error:
        load_release_formats("EN", root)
    message = str(error.value)
    assert "listed source file is missing" in message
    assert "review-only" in message
    assert "LD-14: Approved section missing" in message
    assert main(args) == 2
    assert "review-only" in capsys.readouterr().out

    # Successful source checks are distinct from applicable optional files.
    content = b"<p>{{borrower.full_name}}</p>"
    (directory / "approved.html").write_bytes(content)
    entries[:] = [
        {"code": code, "file": "approved.html", "sha256": sha256(content).hexdigest(),
         "title": code, "required_fields": ["borrower.full_name"]}
        for code in AGREEMENT_CODES
    ]
    write()
    assert main(["--root", str(root)]) == 0
    assert "Actual case data, legal approval" in capsys.readouterr().out
    assert main(args) == 2
    message = capsys.readouterr().out
    assert f"{INSURANCE_CODE}: Missing approved source" in message
    assert f"{GUARANTEE_CODE}: Missing approved source" in message


@pytest.mark.parametrize("marker", ["[●]", "[ &#9679; ]", "[&bull;]"])
def test_release_rejects_unmapped_word_placeholders(tmp_path, marker):
    import json
    from hashlib import sha256

    from app.modules.documents.services.fixed_sanction_formats import (
        load_release_formats,
    )

    directory = tmp_path / "EN"
    directory.mkdir()
    content = f"<p>Loan amount: {marker}</p>".encode()
    (directory / "agreement.html").write_bytes(content)
    entries = [{"code": code, "file": "agreement.html", "sha256": sha256(content).hexdigest(),
                "title": code, "required_fields": []} for code in AGREEMENT_CODES]
    (directory / "manifest.json").write_text(json.dumps(
        {"version": 1, "approval_reference": "SYNTHETIC TEST", "sections": entries}), encoding="utf-8")
    with pytest.raises(ValueError, match="Unmapped Word placeholders"):
        load_release_formats("EN", tmp_path)


def test_private_release_root_is_shared_without_fallback(monkeypatch, tmp_path):
    from app.modules.documents.services import fixed_sanction_formats as formats

    bundled = tmp_path / "bundled"
    bundled.mkdir()
    monkeypatch.setattr(formats, "FORMAT_ROOT", bundled)
    private = tmp_path / "private_release"
    monkeypatch.setenv("SANCTION_FORMATS_ROOT", str(private))
    assert formats.release_format_root() == private
    assert formats.load_release_formats("EN") is None
    monkeypatch.setenv("SANCTION_FORMATS_ROOT", "relative/folder")
    with pytest.raises(ValueError, match="absolute private"):
        formats.load_release_formats("EN")
    # An explicit CLI root still permits a source-only integrity check.
    assert formats.load_release_formats("EN", private) is None
    monkeypatch.delenv("SANCTION_FORMATS_ROOT")
    assert formats.release_format_root() == bundled
