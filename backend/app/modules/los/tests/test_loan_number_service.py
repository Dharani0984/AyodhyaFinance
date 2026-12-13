from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import threading

from sqlalchemy import (BigInteger, Column, DateTime, Integer, JSON, MetaData,
                        String, Table, UniqueConstraint, create_engine, select)

from app.modules.los.services import loan_number_service as service
from app.shared.events.contracts import CreditApprovedV1, LOAN_NUMBER_GENERATED


def _database(monkeypatch, tmp_path, configuration=None):
    engine = create_engine(f"sqlite:///{tmp_path / 'numbers.db'}", connect_args={"timeout": 30})
    metadata = MetaData()
    tables = {}
    tables["loan_numbers"] = Table("loan_numbers", metadata,
        Column("id", Integer, primary_key=True), Column("loan_number", String(32), unique=True, nullable=False),
        Column("application_id", BigInteger, unique=True, nullable=False), Column("branch_id", BigInteger, nullable=False),
        Column("product_code", String(40), nullable=False), Column("year_2", String(2), nullable=False),
        Column("sequence_no", BigInteger, nullable=False), Column("status", String(12), nullable=False),
        Column("generated_at", DateTime, nullable=False), Column("approved_by", BigInteger, nullable=False),
        Column("voided_at", DateTime), Column("void_reason", String(500)), Column("generated_event_id", String(36)),
        UniqueConstraint("branch_id", "product_code", "year_2", "sequence_no"))
    tables["loan_number_counters"] = Table("loan_number_counters", metadata,
        Column("series_key", String(80), primary_key=True), Column("year_2", String(2), nullable=False),
        Column("next_sequence", BigInteger, nullable=False))
    tables["workflow_master"] = Table("workflow_master", metadata,
        Column("id", Integer, primary_key=True), Column("configuration", JSON), Column("updated_at", DateTime))
    tables["workflow_master_versions"] = Table("workflow_master_versions", metadata,
        Column("id", Integer, primary_key=True), Column("status", String(32)), Column("configuration", JSON),
        Column("approved_at", DateTime))
    tables["application_details"] = Table("application_details", metadata,
        Column("id", BigInteger, primary_key=True), Column("application_number", String(80)))
    tables["los_summary"] = Table("los_summary", metadata,
        Column("application_id", BigInteger, primary_key=True), Column("stage", String(50)),
        Column("sub_stage", String(100)), Column("status", String(50)), Column("stage_entered_at", DateTime))
    tables["credit_workflow_state"] = Table("credit_workflow_state", metadata,
        Column("application_id", BigInteger, primary_key=True), Column("step_state", JSON),
        Column("updated_at", DateTime))
    tables["stage_history"] = Table("stage_history", metadata,
        Column("id", Integer, primary_key=True), Column("application_id", BigInteger), Column("actor_id", BigInteger),
        Column("from_stage", String(50)), Column("to_stage", String(50)), Column("from_sub_stage", String(100)),
        Column("to_sub_stage", String(100)), Column("from_status", String(50)), Column("to_status", String(50)),
        Column("remarks", String(500)), Column("elapsed_seconds", Integer), Column("created_at", DateTime))
    metadata.create_all(engine)
    config = configuration or {"products": {"PERSONAL_EMPLOYEE": {"credit_workspace": {
        "loan_number_format": "AF{YY}{SEQ:05d}", "loan_number_branch_series": {}}}}}
    with engine.begin() as connection:
        connection.execute(tables["workflow_master"].insert().values(id=1, configuration=config,
            updated_at=datetime(2026, 1, 1)))
        for app_id in range(1, 51):
            connection.execute(tables["los_summary"].insert().values(application_id=app_id,
                stage="Credit", sub_stage="Credit Approval", status="Pending Review"))
            connection.execute(tables["credit_workflow_state"].insert().values(application_id=app_id,
                step_state={"Conditions Review": "Pending"}, updated_at=datetime(2026, 1, 1)))
    monkeypatch.setattr(service, "database", lambda _: engine)
    monkeypatch.setattr(service, "table", lambda _, name: tables[name])
    return engine, tables


def _event(app_id, branch=1, product="PERSONAL_EMPLOYEE", approved_at="2026-12-13T10:00:00"):
    return CreditApprovedV1(event_id=f"credit-{app_id}", application_id=app_id,
        application_number=f"APP-{app_id}", branch_id=branch, product_code=product,
        approved_amount="300000", tenure_months=24, annual_rate_pct="20", cam_version=1,
        approved_at=approved_at, approved_by=99)


def test_default_number_format_and_parallel_approval_are_unique(monkeypatch, tmp_path):
    engine, tables = _database(monkeypatch, tmp_path)
    generated = []
    lock = threading.Lock()
    monkeypatch.setattr(service.event_bus, "publish", lambda name, version, event:
        (lock.acquire(), generated.append((name, event)), lock.release()) if name == LOAN_NUMBER_GENERATED else None)
    monkeypatch.setattr(service, "publish_event", lambda event: None)
    with ThreadPoolExecutor(max_workers=50) as pool:
        rows = list(pool.map(lambda app_id: service._credit_approved(_event(app_id)), range(1, 51)))
    numbers = [row["loan_number"] for row in rows]
    assert len(set(numbers)) == 50
    assert set(numbers) == {f"AF26{sequence:05d}" for sequence in range(1, 51)}
    assert len(generated) == 50
    with engine.connect() as connection:
        assert connection.scalar(select(tables["loan_number_counters"].c.next_sequence)) == 51


def test_product_branch_format_mapping_idempotence_and_void_never_reuses(monkeypatch, tmp_path):
    configuration = {"products": {
        "PERSONAL_EMPLOYEE": {"credit_workspace": {
            "loan_number_format": "PX{YY}{SEQ:04d}", "loan_number_branch_series": {"2": {"format": "B{BRANCH}-{PRODUCT}-{YY}-{SEQ:03d}"}}}},
        "SECOND_PRODUCT": {"credit_workspace": {"loan_number_format": "SP{YY}-{SEQ:03d}"}},
    }}
    engine, tables = _database(monkeypatch, tmp_path, configuration)
    published = []
    monkeypatch.setattr(service.event_bus, "publish", lambda name, version, event: published.append(event))
    monkeypatch.setattr(service, "publish_event", lambda event: None)
    first = service._credit_approved(_event(1))
    assert first["loan_number"] == "PX260001"
    # Replayed final approval returns the same number and emits no duplicate event.
    replay = service._credit_approved(_event(1))
    assert replay["loan_number"] == first["loan_number"]
    assert len(published) == 1
    branch_number = service._credit_approved(_event(2, branch=2))
    assert branch_number["loan_number"] == "B2-PERSONALEMPLOYEE-26-002"
    voided = service.void_loan_number_for_application(1, "Cancelled before disbursal", actor_id=5)
    assert voided["status"] == "VOID"
    assert service.get_loan_number(1) == "PX260001"
    next_number = service._credit_approved(_event(3))
    assert next_number["loan_number"] == "PX260003"
    product_number = service._credit_approved(_event(4, product="SECOND_PRODUCT"))
    assert product_number["loan_number"] == "SP26-004"
    with engine.connect() as connection:
        rows = connection.execute(select(tables["loan_numbers"].c.loan_number,
            tables["loan_numbers"].c.status).order_by(tables["loan_numbers"].c.id)).all()
    assert rows[0] == ("PX260001", "VOID")


def test_future_dated_approved_format_is_not_active_early(monkeypatch, tmp_path):
    configuration = {"products": {"PERSONAL_EMPLOYEE": {"credit_workspace": {
        "loan_number_format": "NEW{YY}{SEQ:05d}", "loan_number_effective_from": "2027-01-01"}}}}
    engine, tables = _database(monkeypatch, tmp_path, configuration)
    old_configuration = {"products": {"PERSONAL_EMPLOYEE": {"credit_workspace": {
        "loan_number_format": "OLD{YY}{SEQ:05d}"}}}}
    with engine.begin() as connection:
        connection.execute(tables["workflow_master_versions"].insert().values(id=1,
            status="APPROVED", configuration=old_configuration, approved_at=datetime(2026, 1, 1)))
    monkeypatch.setattr(service.event_bus, "publish", lambda *args: None)
    monkeypatch.setattr(service, "publish_event", lambda event: None)
    result = service._credit_approved(_event(1, approved_at="2026-12-13T10:00:00"))
    assert result["loan_number"] == "OLD2600001"

