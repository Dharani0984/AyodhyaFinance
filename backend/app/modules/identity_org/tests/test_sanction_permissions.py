from app.modules.identity_org.services.sanction_permissions import (
    SANCTION_SUBMIT, SANCTION_APPROVE, SANCTION_ACCEPTANCE, SANCTION_SINGLE,
    effective_sanction_permissions, combine_sanction_permissions,
)


def test_existing_sanction_roles_keep_normal_actions_but_single_is_opt_in():
    permissions = effective_sanction_permissions("SANCTION", {})
    assert permissions[SANCTION_SUBMIT] and permissions[SANCTION_APPROVE] and permissions[SANCTION_ACCEPTANCE]
    assert not permissions[SANCTION_SINGLE]
    assert not any(effective_sanction_permissions("BM", {}).values())


def test_single_approval_requires_both_actions_for_same_eligible_role():
    full = effective_sanction_permissions("SANCTION", {SANCTION_SINGLE: True})
    assert combine_sanction_permissions([full])[SANCTION_SINGLE]
    maker = effective_sanction_permissions("SANCTION", {SANCTION_SINGLE: True, SANCTION_APPROVE: False})
    checker = effective_sanction_permissions("SANCTION", {SANCTION_SUBMIT: False})
    assert not combine_sanction_permissions([maker, checker])[SANCTION_SINGLE]
    assert not combine_sanction_permissions([])[SANCTION_SINGLE]


def test_explicit_denial_revokes_default_permission():
    assert not effective_sanction_permissions("SANCTION", {SANCTION_APPROVE: False})[SANCTION_APPROVE]


def test_case_permissions_are_scoped_to_active_branch_and_eligible_role(monkeypatch):
    from sqlalchemy import Boolean, Column, Integer, MetaData, String, Table, create_engine
    from app.modules.identity_org.services import identity_service
    engine = create_engine("sqlite://")
    meta = MetaData()
    branches = Table("branches", meta, Column("id", Integer, primary_key=True),
                     Column("active", Boolean))
    matrix = Table("role_permission", meta, Column("role_id", Integer),
                   Column("permission_code", String), Column("is_allowed", Boolean))
    meta.create_all(engine)
    with engine.begin() as connection:
        connection.execute(branches.insert(), [{"id": 5, "active": True}, {"id": 2, "active": True},
                                                {"id": 3, "active": False}])
        connection.execute(matrix.insert(), [{"role_id": 10, "permission_code": SANCTION_SINGLE, "is_allowed": True},
                                              {"role_id": 20, "permission_code": SANCTION_APPROVE, "is_allowed": False}])
    monkeypatch.setattr(identity_service, "table", lambda _db, name: meta.tables[name])
    monkeypatch.setattr(identity_service, "database", lambda _db: engine)
    monkeypatch.setattr(identity_service, "effective_branch_conditions", lambda table: [table.c.active.is_(True)])
    monkeypatch.setattr(identity_service, "identify", lambda _user, branch: {
        5: [{"role_id": 10, "code": "SANCTION"}],
        2: [{"role_id": 20, "code": "SANCTION"}, {"role_id": 10, "code": "SM"}],
        3: [{"role_id": 10, "code": "SANCTION"}],
    }.get(branch, []))
    # Legacy OPS ownership blocked the same sanction person's verification.
    assert not identity_service.sanction_permissions(7, 5, {"OPS"})[SANCTION_ACCEPTANCE]
    assert identity_service.sanction_permissions(7, 5, {"SANCTION"})[SANCTION_ACCEPTANCE]
    assert identity_service.sanction_permissions(7, 5, {"SANCTION"})[SANCTION_SINGLE]
    assert not identity_service.sanction_permissions(7, 2, {"SANCTION"})[SANCTION_SINGLE]
    assert not identity_service.sanction_permissions(7, 2, {"SANCTION"})[SANCTION_APPROVE]
    assert not any(identity_service.sanction_permissions(7, 3, {"SANCTION"}).values())
