"""Sanction permission catalog. Existing roles retain their normal actions until
explicitly overridden; single approval is always opt-in through approved RBAC."""
SANCTION_SUBMIT = "los.sanction.submit"
SANCTION_APPROVE = "los.sanction.approve"
SANCTION_ACCEPTANCE = "los.sanction.acceptance"
SANCTION_SINGLE = "los.sanction.single_approval"
SANCTION_PERMISSIONS = (SANCTION_SUBMIT, SANCTION_APPROVE, SANCTION_ACCEPTANCE, SANCTION_SINGLE)


def effective_sanction_permissions(role_code, configured):
    default = role_code in {"SANCTION", "ADMIN"}
    return {code: bool(configured.get(code, default and code != SANCTION_SINGLE))
            for code in SANCTION_PERMISSIONS}


def combine_sanction_permissions(role_permissions):
    """Single approval must be granted together with submit and approve on ONE
    eligible role, never assembled from unrelated roles."""
    grants = list(role_permissions)
    result = {code: any(row.get(code, False) for row in grants) for code in SANCTION_PERMISSIONS}
    result[SANCTION_SINGLE] = any(all(row.get(code, False) for code in
        (SANCTION_SUBMIT, SANCTION_APPROVE, SANCTION_SINGLE)) for row in grants)
    return result
