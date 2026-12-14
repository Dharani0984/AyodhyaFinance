from app.modules.documents.services.document_access import can_generate_pack


def test_sanction_role_can_generate_pre_disbursal_pack_only_at_sanction():
    assert can_generate_pack({"SANCTION"}, "PRE_DISBURSAL", "Sanction")
    assert not can_generate_pack({"SANCTION"}, "POST_DISBURSAL", "Sanction")
    assert not can_generate_pack({"SANCTION"}, "PRE_DISBURSAL", "Post-Ops")


def test_credit_analyst_cannot_generate_document_pack():
    assert not can_generate_pack({"CREDIT_ANALYST"}, "PRE_DISBURSAL", "Sanction")


def test_operations_and_admin_roles_keep_pack_generation_access():
    for role in ("OPS", "POSTOPS", "POST_OPS", "ADMIN", "SUPER_ADMIN"):
        assert can_generate_pack({role}, "PRE_DISBURSAL", "Sanction")
        assert can_generate_pack({role}, "POST_DISBURSAL", "Post-Ops")
