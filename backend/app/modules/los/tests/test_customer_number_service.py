from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    select,
)

from app.modules.los.services import customer_number_service as service


@pytest.fixture
def customer_db(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'customers.db'}", connect_args={"timeout": 30})
    meta = MetaData()
    customers = Table("customers", meta, Column("id", Integer, primary_key=True),
        Column("customer_code", String, unique=True), Column("full_name", String),
        Column("mobile", String), Column("email", String), Column("customer_type", String),
        Column("onboarding_pan", String, unique=True), Column("onboarding_profile", JSON),
        Column("onboarding_lead_number", String, unique=True), Column("created_at", DateTime))
    guard = Table("customer_identity_guard", meta, Column("id", Integer, primary_key=True),
        Column("revision", BigInteger))
    meta.create_all(engine)
    with engine.begin() as connection:
        connection.execute(guard.insert().values(id=1, revision=0))
    monkeypatch.setattr(service, "database", lambda _: engine)
    monkeypatch.setattr(service, "table", lambda _, name: meta.tables[name])
    return engine, customers


def test_pan_or_mobile_reuses_existing_identity(customer_db):
    first = service.resolve_customer(full_name="Test Person", mobile="9999999991", pan="ABCDE1234F")
    assert service.resolve_customer(full_name="Test Person", mobile="9999999992", pan="ABCDE1234F") == first
    assert service.resolve_customer(full_name="Test Person", mobile="+919999999991") == first
    with pytest.raises(HTTPException) as error:
        service.resolve_customer(full_name="Different Person", mobile="9999999991")
    assert error.value.status_code == 409
    with customer_db[0].connect() as connection:
        assert len(connection.execute(select(customer_db[1])).all()) == 1


def test_parallel_same_identity_assigns_one_number(customer_db):
    with ThreadPoolExecutor(max_workers=12) as pool:
        rows = list(pool.map(lambda _: service.resolve_customer(
            full_name="Test Person", mobile="9999999991"), range(25)))
    assert len(set(rows)) == 1


def test_party_number_is_server_assigned_and_preserved_on_draft(customer_db):
    payload = {"parties": [{"party_id": "G1", "full_name": "Test Person", "mobile": "9999999991",
        "customer_id": 999, "customer_code": "FAKE"}]}
    saved = service.number_case_parties(payload, {}, True)
    party = saved["parties"][0]
    assert party["customer_code"].startswith("CUS-")
    assert party["customer_id"] != 999
    assert service.number_case_parties(payload, saved, False)["parties"][0]["customer_code"] == party["customer_code"]
    payload["parties"][0]["mobile"] = "9999999992"
    assert "customer_id" not in service.number_case_parties(payload, saved, False)["parties"][0]
