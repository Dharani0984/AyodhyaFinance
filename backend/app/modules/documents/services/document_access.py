"""Authorization rules for loan document pack generation."""

OPERATIONS_PACK_ROLES = frozenset({"OPS", "POSTOPS", "POST_OPS", "ADMIN", "SUPER_ADMIN"})


def can_generate_pack(role_codes, pack_stage, case_stage=None):
    """Allow Operations generally; Sanction may create only pre-disbursal packs for Sanction cases."""
    roles = {str(code or "").strip().upper() for code in role_codes}
    if roles.intersection(OPERATIONS_PACK_ROLES):
        return True
    return (
        str(pack_stage or "").strip().upper() == "PRE_DISBURSAL"
        and "SANCTION" in roles
        and str(case_stage or "").strip().casefold() == "sanction"
    )
