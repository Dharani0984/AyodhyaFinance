import pytest

from app.modules.documents.public import select_sanction_templates, require_sanction_pair
from app.modules.los.services.post_sanction_rules import sanction_document_manifest, sanction_documents_reviewed
from app.modules.los.services.sanction_execution import execution_pair, validate_manual_copies


def template(code, version, **changes):
    return dict(doc_code=code, version=version, product_code="PERSONAL_EMPLOYEE", stage="PRE_DISBURSAL",
                approval_status="APPROVED", language="EN", customer_facing=True, include_in_pack=True,
                signers=["borrower", "co_borrower", "guarantor"], sort_order=version, **changes)


def test_approved_versions_and_language_only():
    rows = [template("ABFPL/PL/LD-01", 1), template("ABFPL/PL/LD-01", 2), template("ABFPL/PL/LD-02", 3),
            dict(template("KFS", 4), approval_status="DRAFT"),
            dict(template("ABFPL/PL/LD-01", 5), language="TE"),
            dict(template("ABFPL/PL/LD-01", 9), product_code="*"),
            dict(template("OTHER", 1), condition_json={"execution_stage":"POST_OPS"})]
    chosen = select_sanction_templates(rows, {"product_code": "PERSONAL_EMPLOYEE", "co_borrower": {"name":"test"}}, "EN")
    assert [(row["doc_code"], row["version"]) for row in chosen] == [("ABFPL/PL/LD-01", 2), ("ABFPL/PL/LD-02", 3)]
    assert chosen[0]["signers"] == ["borrower", "co_borrower"]


def manifest_state():
    docs = [dict(id=i, category="SANCTION_TEMPLATE", doc_code=code, template_version_id=i+10,
                 sha256=f"source-{i}", language="English") for i, code in [(1,"ORDER"),(2,"MITC")]]
    sanction = dict(approved_at="today", document_mode="APPROVED_TEMPLATES", document_language="English",
                    document_ids=[1,2], document_review={"documents":{"1":"source-1","2":"source-2"},"reviewed_by":5})
    return {"sanction":sanction,"documents":docs}


def test_two_actual_approved_docs_without_invented_kfs():
    state = manifest_state()
    assert sanction_document_manifest(state) == {"1":"source-1","2":"source-2"}
    assert sanction_documents_reviewed(state)
    assert [x["doc_code"] for x in execution_pair(state,"English")] == ["ORDER","MITC"]
    with pytest.raises(ValueError):
        execution_pair(state,"Telugu")
    state["sanction"]["document_ids"].append(3)
    assert not sanction_documents_reviewed(state)


def test_manual_requires_each_distinct_signed_artifact_bound_to_current_review():
    pair = execution_pair(manifest_state(),"English")
    copies = {"1":{"id":11,"source_sha256":"source-1","sha256":"signed-1"},
              "2":{"id":12,"source_sha256":"source-2","sha256":"signed-2"}}
    assert len(validate_manual_copies(pair,copies)) == 2
    with pytest.raises(ValueError):
        validate_manual_copies(pair, {"1":copies["1"]})
    for invalid in ({"sha256":"source-2"},{"sha256":"signed-1"},{"source_sha256":"stale"},{"id":11},{"source_document_id":1}):
        with pytest.raises(ValueError):
            validate_manual_copies(pair,dict(copies,**{"2":dict(copies["2"],**invalid)}))


def test_post_ops_selection_requires_explicit_stage_and_excludes_sanction():
    rows = [template("ABFPL/PL/LD-01", 1), template("AGREEMENT", 1, condition_json={"execution_stage":"POST_OPS"}),
            template("AGREEMENT", 2, condition_json={"execution_stage":"POST_OPS"})]
    context = {"product_code":"PERSONAL_EMPLOYEE"}
    result = select_sanction_templates(rows, context, "EN", execution_stage="POST_OPS")
    assert [(row["doc_code"],row["version"]) for row in result] == [("AGREEMENT",2)]
    assert [row["doc_code"] for row in select_sanction_templates(rows, context, "EN")] == ["ABFPL/PL/LD-01"]


def test_new_sanction_issuance_requires_separate_approved_order_and_kfs():
    order = template("ABFPL/PL/LD-01", 1)
    kfs = template("ABFPL/PL/LD-02", 2)
    mitc = template("ABFPL/PL/LD-03", 3)
    ctx = {"product_code":"PERSONAL_EMPLOYEE"}
    approved = select_sanction_templates([order, kfs, mitc], ctx, "EN")
    assert require_sanction_pair(approved) == [order | {"signers":["borrower"]}, kfs | {"signers":["borrower"]}]
    for invalid in (dict(kfs, approval_status="DRAFT"), dict(kfs, language="TE")):
        with pytest.raises(ValueError, match="LD-02"):
            require_sanction_pair(select_sanction_templates([order, invalid, mitc], ctx, "EN"))

def test_product_assignment_is_current_and_does_not_resurrect_old_versions():
    agreement = template("ABFPL/PL/LD-14", 1)
    insurance = template("ABFPL/PL/LD-10", 2, condition_json={"insurance_elected": True})
    other = template("ABFPL/PL/LD-03", 3)
    context = {"product_code": "PERSONAL_EMPLOYEE", "insurance_election": "OPT_IN"}
    rows = [agreement, insurance, other,
            dict(agreement, version=9, product_code="OTHER_PRODUCT"),
            dict(insurance, version=9, language="TE")]
    assert {r["doc_code"] for r in select_sanction_templates(rows, context, "EN", "POST_OPS")} == {
        agreement["doc_code"], insurance["doc_code"]}
    assert [r["doc_code"] for r in select_sanction_templates(rows, dict(context, insurance_election="OPT_OUT"), "EN", "POST_OPS")] == [agreement["doc_code"]]
    rows += [dict(agreement, version=10, include_in_pack=False),
             dict(agreement, version=99, product_code="*"),
             dict(insurance, version=3, condition_json={"execution_stage": "UNASSIGNED"})]
    assert not select_sanction_templates(rows, context, "EN", "POST_OPS")
