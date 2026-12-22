import importlib

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, select

from app.modules.los.services.document_parties import (
    case_checklist_evidence,
    validate_document_party,
)


def test_only_actual_saved_party_can_be_associated():
    parties = {"parties": [
        {"party_id": "co1", "party_type": "CO_APPLICANT", "full_name": "Test Co-applicant"},
        {"party_id": "g1", "party_type": "GUARANTOR", "full_name": "Test Guarantor"},
        {"party_id": "g2", "party_type": "GUARANTOR", "full_name": "Test Guarantor Two"},
    ]}
    assert validate_document_party(None, parties) is None
    assert validate_document_party("BORROWER", parties) == "BORROWER"
    assert validate_document_party("party:g2", parties) == "party:g2"
    with pytest.raises(HTTPException) as denied:
        validate_document_party("party:another-case", parties)
    assert denied.value.status_code == 422
    parties["parties"].append(parties["parties"][0])
    with pytest.raises(HTTPException):
        validate_document_party("party:co1", parties)


def test_party_migration_preserves_legacy_evidence_and_substitutes_do_not_count():
    migration = importlib.import_module("services.los.alembic.versions.0050_document_party_reference")
    engine = create_engine("sqlite://")
    schema = MetaData()
    for name in ("application_documents", "application_stage_documents"):
        Table(name, schema, Column("id", Integer, primary_key=True), Column("file_name", String))
    schema.create_all(engine)
    with engine.begin() as connection:
        for table in schema.tables.values():
            connection.execute(table.insert().values(id=1, file_name="legacy.pdf"))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()
        for name in schema.tables:
            evidence = Table(name, MetaData(), autoload_with=connection)
            connection.execute(evidence.insert(), [
                {"id": 2, "file_name": "borrower.pdf", "party_reference": "BORROWER"},
                {"id": 3, "file_name": "guarantor.pdf", "party_reference": "party:g2"},
            ])
            assert connection.execute(select(evidence.c.file_name).where(
                case_checklist_evidence(evidence)).order_by(evidence.c.id)).scalars().all() == ["legacy.pdf", "borrower.pdf"]


def test_master_party_requirements_are_per_party_and_preserve_borrower_gate():
    from app.modules.los.services.document_parties import (
        borrower_requirement,
        master_party_requirements,
    )
    item = {"document_code": "PAN", "name": "PAN", "mandatory": True,
            "master_config": {"applies_to": ["BORROWER", "CO_BORROWER", "GUARANTOR"]}}
    parties = {"parties": [{"party_id": "C1", "party_type": "CO_APPLICANT", "full_name": "Co applicant"},
                          {"party_id": "G1", "party_type": "GUARANTOR", "full_name": "Guarantor"}]}
    docs = [{"category": "pan", "party_reference": "BORROWER", "review_status": "VERIFIED"},
            {"category": "pan", "party_reference": "party:C1", "review_status": "PENDING"}]
    assert borrower_requirement(item)
    assert [r["done"] for r in master_party_requirements([item], parties, docs)] == [True, False]
    assert [r["done"] for r in master_party_requirements([item], parties, docs, verified=True)] == [False, False]
    docs[1]["review_status"] = "VERIFIED"
    docs.append({"category": "pan", "party_reference": "party:G1", "review_status": "VERIFIED"})
    assert all(r["done"] for r in master_party_requirements([item], parties, docs, verified=True))
