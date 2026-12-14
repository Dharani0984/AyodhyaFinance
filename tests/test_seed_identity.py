from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, select

from ayodhya.seed import SEED_COUNTS, deterministic_employee_contact, find_or_add_employee


def _users(connection):
    metadata = MetaData()
    users = Table("identity_users", metadata,
        Column("id", Integer, primary_key=True),
        Column("employee_code", String(80), unique=True),
        Column("email", String(255), unique=True),
        Column("mobile", String(24), unique=True),
        Column("password_hash", String(255)),
        Column("status", String(24)),
        Column("full_name", String(255)),
    )
    metadata.create_all(connection)
    return users


def test_seed_employee_contacts_are_deterministic_and_order_independent():
    first = deterministic_employee_contact("CREDITMGR002")
    assert first == deterministic_employee_contact("CREDITMGR002")
    assert first != deterministic_employee_contact("CREDITMGR001")
    assert first[0] == "creditmgr002@seed.invalid"
    assert first[1].startswith("+917")


def test_seed_relocates_old_mobile_collision_and_is_idempotent():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        users = _users(connection)
        _, old_mobile = deterministic_employee_contact("CREDITMGR002")
        connection.execute(users.insert().values(employee_code="OLD-SEED", email="old@example.test",
            mobile=old_mobile, password_hash="preserve", status="active", full_name="Old seeded account"))

        SEED_COUNTS.update(created=0, updated=0, skipped=0)
        created = find_or_add_employee(connection, users, "CREDITMGR002", "Credit Manager Two", "password-12345", lambda value: f"hash:{value}")
        old = connection.execute(select(users).where(users.c.employee_code == "OLD-SEED")).mappings().one()
        assert created["employee_code"] == "CREDITMGR002"
        assert created["mobile"] == old_mobile
        assert old["mobile"] != old_mobile
        assert old["password_hash"] == "preserve"

        counts_after_first = connection.execute(select(users.c.id)).all()
        rerun = find_or_add_employee(connection, users, "CREDITMGR002", "Credit Manager Two", "password-12345", lambda value: f"hash:{value}")
        counts_after_second = connection.execute(select(users.c.id)).all()
        assert rerun["id"] == created["id"]
        assert len(counts_after_first) == len(counts_after_second) == 2


def test_seed_matches_by_code_then_email_and_preserves_password_hash():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        users = _users(connection)
        email, mobile = deterministic_employee_contact("CREDITANALYST001")
        connection.execute(users.insert().values(employee_code="CREDITANALYST001", email=email,
            mobile=mobile, password_hash="existing-hash", status="active", full_name="Old name"))
        row = find_or_add_employee(connection, users, "CREDITANALYST001", "Credit Analyst One", "password-12345", lambda value: f"hash:{value}")
        assert row["password_hash"] == "existing-hash"
        assert row["full_name"] == "Credit Analyst One"
        assert SEED_COUNTS["updated"] >= 1


def test_seeded_employee_counts_stay_fixed_on_two_reruns():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        users = _users(connection)
        for _ in range(3):
            for code in ("CREDITMGR001", "CREDITMGR002", "CREDITANALYST001", "CREDITANALYST002"):
                find_or_add_employee(connection, users, code, code, "password-12345", lambda value: f"hash:{value}")
            row_count = connection.execute(select(users.c.id)).all()
            assert len(row_count) == 4
        mobiles = connection.execute(select(users.c.mobile)).scalars().all()
        emails = connection.execute(select(users.c.email)).scalars().all()
        assert len(set(mobiles)) == len(set(emails)) == 4
