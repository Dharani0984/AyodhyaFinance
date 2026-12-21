import pytest
from app.modules.documents.services.sanction_policy import resolve_sanction_policy
from app.modules.documents.services.workflow_configuration import personal_defaults


def policy():
    rules = personal_defaults()
    codes = ["ABFPL/PL/LD-02", "ABFPL/PL/LD-10", "AGREEMENT", "DEED", "WELCOME", "SCHEDULE"]
    for i, rule in enumerate(rules, 1):
        rule["template_id"] = i
    templates = [dict(id=i, doc_code=code, approval_status="APPROVED", product_code="PERSONAL_EMPLOYEE",
                      language="EN", html_body="<p>Approved sample</p>") for i, code in enumerate(codes, 1)]
    return {"id":9, "version":2, "rules":rules}, templates


@pytest.mark.parametrize("context,expected", [
    ({"insurance_election":"OPT_OUT"}, [("ABFPL/PL/LD-02", ["borrower"])]),
    ({"insurance_election":"OPT_IN"}, [("ABFPL/PL/LD-02", ["borrower"]), ("ABFPL/PL/LD-10", ["borrower"])]),
    ({"insurance_election":"OPT_IN", "co_borrower":{"name":"Test"}, "insurance_joint_life":True},
     [("ABFPL/PL/LD-02", ["borrower","co_borrower"]), ("ABFPL/PL/LD-10", ["borrower","co_borrower"])]),
    ({"insurance_election":"OPT_IN", "co_borrower":{"name":"Test"}, "insurance_joint_life":False},
     [("ABFPL/PL/LD-02", ["borrower","co_borrower"]), ("ABFPL/PL/LD-10", ["borrower"])]),
])
def test_only_applicable_sanction_documents(context, expected):
    config, templates = policy()
    selected = resolve_sanction_policy(config, templates, {"product_code":"PERSONAL_EMPLOYEE", **context}, "EN")
    assert [(row["doc_code"],row["signers"]) for row in selected] == expected
    assert all(row["workflow_configuration_id"] == 9 and not row["estamp"] for row in selected)


def test_missing_joint_life_and_election_block_generation():
    config, templates = policy()
    with pytest.raises(ValueError, match="Joint-life"):
        resolve_sanction_policy(config, templates, {"product_code":"PERSONAL_EMPLOYEE",
            "insurance_election":"OPT_IN","co_borrower":{"name":"Test"}}, "EN")
    with pytest.raises(ValueError, match="insurance election"):
        resolve_sanction_policy(config, templates, {"product_code":"PERSONAL_EMPLOYEE","insurance_offered":True}, "EN")


def test_kfs_and_approved_templates_not_optional():
    config, templates = policy()
    context = {"product_code":"PERSONAL_EMPLOYEE"}
    config["rules"][0]["requirement"] = "OPTIONAL"
    with pytest.raises(ValueError, match="mandatory KFS"):
        resolve_sanction_policy(config, templates, context, "EN")
    config["rules"][0]["requirement"] = "MANDATORY"
    templates[0]["approval_status"] = "DRAFT"
    with pytest.raises(ValueError, match="approved template"):
        resolve_sanction_policy(config, templates, context, "EN")


def test_collected_data_cannot_override_authoritative_terms():
    from app.modules.documents.services.sanction_policy import merge_collected_values
    approved = {"credit": {"sanction_validity_days": 30, "rate": 25}, "approved_credit.amount": 50000}
    values = merge_collected_values(approved, [("credit", {"credit.rate": 5,
        "credit.sanction_validity_days": 999, "approved_credit.amount": 1, "credit.review_reference": "CR-1"})])
    assert values == {**approved, "credit.review_reference": "CR-1"}
