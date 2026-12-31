import pytest
from app.modules.documents.services.postops_policy import resolve_postops_policy
from app.modules.documents.services.workflow_configuration import personal_defaults


def sample():
    rules = personal_defaults()
    codes = ["ABFPL/PL/LD-02", "INSURANCE", "CONSOLIDATED", "DEED", "WELCOME", "SCHEDULE"]
    for idx, rule in enumerate(rules, 1):
        rule["template_id"] = idx
    rows = [dict(id=idx, doc_code=code, approval_status="APPROVED", product_code="PERSONAL_EMPLOYEE",
                 language="EN", html_body="<p>Test only</p>") for idx, code in enumerate(codes, 1)]
    return {"id": 1, "version": 2, "rules": rules}, rows


@pytest.mark.parametrize("parties,expected", [
    ({}, [("CONSOLIDATED", ["borrower", "company"])]),
    ({"co_borrower": {"name": "Test"}}, [("CONSOLIDATED", ["borrower", "co_borrower", "company"])]),
    ({"guarantor": {"name": "Test"}}, [("CONSOLIDATED", ["borrower", "guarantor", "company"]), ("DEED", ["guarantor"])]),
])
def test_postops_selection(parties, expected):
    config, rows = sample()
    result = resolve_postops_policy(config, rows, {"product_code": "PERSONAL_EMPLOYEE", **parties}, "EN")
    assert [(row["doc_code"], row["signers"]) for row in result] == expected
    assert all(row["workflow_configuration_version"] == 2 for row in result)


def test_postops_mandatory_consolidated_and_deed_cannot_be_removed():
    config, rows = sample()
    context = {"product_code": "PERSONAL_EMPLOYEE", "guarantor": {"name": "Test"}}
    config["rules"][2]["estamp"] = False
    with pytest.raises(ValueError, match="mandatory consolidated"):
        resolve_postops_policy(config, rows, context, "EN")
    config["rules"][2]["estamp"] = True
    config["rules"].pop(3)
    with pytest.raises(ValueError, match="Deed of Guarantee"):
        resolve_postops_policy(config, rows, context, "EN")


def test_legacy_standalone_sanction_letter_cannot_be_mapped_into_postops():
    config, rows = sample()
    rows[2]["doc_code"] = "ABFPL/PL/LD-01"
    with pytest.raises(ValueError, match="standalone"):
        resolve_postops_policy(config, rows, {"product_code": "PERSONAL_EMPLOYEE"}, "EN")


def test_configured_postops_database_readiness_and_render(monkeypatch, tmp_path):
    from sqlalchemy import Column, Integer, JSON, MetaData, String, Table, create_engine
    from app.shared import db
    from app.modules.documents.services.postops_policy import prepare_configured_postops, render_configured_postops
    from app.modules.documents.tests.test_document_service import _context
    from app.modules.documents.services.document_service import PDFRendererUnavailable
    from pypdf import PdfReader
    from io import BytesIO
    metadata = MetaData()
    configs = Table("workflow_configurations", metadata, Column("id", Integer, primary_key=True),
        Column("version", Integer), Column("product_code", String), Column("sub_product_code", String),
        Column("language", String), Column("approval_status", String), Column("rules", JSON))
    templates = Table("template_versions", metadata, Column("id", Integer, primary_key=True),
        Column("doc_code", String), Column("approval_status", String), Column("product_code", String),
        Column("language", String), Column("html_body", String))
    values = Table("application_template_values", metadata, Column("application_id", Integer),
        Column("source", String), Column("values_json", JSON))
    engine = create_engine(f"sqlite:///{tmp_path / 'documents.sqlite'}")
    metadata.create_all(engine)
    config, rows = sample()
    rows[2]["html_body"] = "<p>Consolidated loan for {{borrower.full_name}}</p>"
    with engine.begin() as connection:
        connection.execute(templates.insert(), rows)
        connection.execute(configs.insert(), [dict(config, product_code="PERSONAL_EMPLOYEE", sub_product_code="STANDARD",
            language="EN", approval_status="APPROVED"), dict(config, id=2, version=3, rules=[], product_code="PERSONAL_EMPLOYEE",
            sub_product_code="STANDARD", language="EN", approval_status="DRAFT")])
    monkeypatch.setattr(db, "database", lambda service: engine)
    monkeypatch.setattr(db, "table", lambda service, name: metadata.tables[name])
    context = _context()
    context["application"]["id"] = 13
    context.update(product_code="PERSONAL_EMPLOYEE", signers=[{"role":"borrower"},{"role":"company"}])
    with pytest.raises(ValueError, match="Documents > Generated PDF rules"):
        prepare_configured_postops(context, "TE")
    _, selected = prepare_configured_postops(context, "EN")
    assert len(selected) == 1 and selected[0]["workflow_configuration_version"] == 2
    try:
        rendered = render_configured_postops(context, "EN")
    except PDFRendererUnavailable:
        pytest.skip("Native PDF renderer unavailable")
    assert "Consolidated loan for Borrower" in PdfReader(BytesIO(rendered[0][1])).pages[0].extract_text()
    context["template_values"].pop("borrower.full_name")
    with pytest.raises(ValueError, match="unresolved fields"):
        prepare_configured_postops(context, "EN")


def test_post_disbursal_requires_two_unsigned_mandatory_documents():
    from app.modules.documents.services.postops_policy import resolve_post_disbursal_policy
    config, rows = sample()
    context = {"product_code": "PERSONAL_EMPLOYEE"}
    selected = resolve_post_disbursal_policy(config, rows, context, "EN")
    assert [(item["doc_code"], item["signing_method"]) for item in selected] == [
        ("WELCOME", "NONE"), ("SCHEDULE", "NONE")]
    config["rules"][-1]["estamp"] = True
    with pytest.raises(ValueError):
        resolve_post_disbursal_policy(config, rows, context, "EN")
    config["rules"].pop()
    with pytest.raises(ValueError, match="welcome letter and repayment schedule"):
        resolve_post_disbursal_policy(config, rows, context, "EN")
