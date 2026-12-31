import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    select,
)

from app.modules.los.services import loan_number_service as service
from app.shared.events.contracts import LOAN_NUMBER_GENERATED, CreditApprovedV1


def _database(monkeypatch, tmp_path, configuration=None):
    engine = create_engine(f"sqlite:///{tmp_path / 'numbers.db'}", connect_args={"timeout": 30})
    metadata = MetaData()
    tables = {}
    tables["loan_numbers"] = Table("loan_numbers", metadata,
        Column("id", Integer, primary_key=True), Column("loan_number", String(32), unique=True, nullable=False),
        Column("application_id", BigInteger, unique=True, nullable=False), Column("customer_id", BigInteger), Column("branch_id", BigInteger, nullable=False),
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
        Column("id", BigInteger, primary_key=True), Column("application_number", String(80)), Column("customer_id", BigInteger))
    tables["credit_decisions"] = Table("credit_decisions", metadata,
        Column("id", Integer, primary_key=True), Column("application_id", BigInteger),
        Column("decision_type", String(50)), Column("decision", String(30)),
        Column("status", String(30)), Column("checker_id", BigInteger))
    tables["los_summary"] = Table("los_summary", metadata,
        Column("application_id", BigInteger, primary_key=True), Column("stage", String(50)),
        Column("sub_stage", String(100)), Column("status", String(50)), Column("stage_entered_at", DateTime),
        Column("assignee_user_id", BigInteger))
    tables["allocation_stage_events"] = Table("allocation_stage_events", metadata,
        Column("id", Integer, primary_key=True), Column("event_key", String(160), unique=True),
        Column("application_id", BigInteger), Column("stage_code", String(40)), Column("source_stage", String(40)),
        Column("created_at", DateTime), Column("result", String(16)), Column("details", JSON))
    tables["credit_workflow_state"] = Table("credit_workflow_state", metadata,
        Column("application_id", BigInteger, primary_key=True), Column("step_state", JSON),
        Column("updated_at", DateTime), Column("decision_locked_at", DateTime))
    tables["post_sanction_workflow_state"] = Table("post_sanction_workflow_state", metadata,
        Column("application_id", BigInteger, primary_key=True), Column("sanction", JSON), Column("payout", JSON))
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
                stage="Pre-Sanction", sub_stage="Conditions Review", status="Credit approved", assignee_user_id=42))
            connection.execute(tables["credit_workflow_state"].insert().values(application_id=app_id,
                step_state={"Conditions Review": "Pending"}, updated_at=datetime(2026, 1, 1),
                decision_locked_at=datetime(2026, 1, 1)))
            connection.execute(tables["application_details"].insert().values(id=app_id, application_number=f"APP-{app_id}", customer_id=app_id+100))
            connection.execute(tables["credit_decisions"].insert().values(application_id=app_id, decision_type="FINAL_CREDIT_APPROVAL", decision="APPROVE", status="APPROVED", checker_id=99))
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



def test_allocation_rolls_back_and_rejects_unapproved_case(monkeypatch, tmp_path):
    import pytest
    engine, tables = _database(monkeypatch, tmp_path)
    with pytest.raises(RuntimeError), engine.begin() as connection:
        row, created = service.allocate_for_final_approval(connection, _event(1))
        assert created and row["customer_id"] == 101
        raise RuntimeError("rollback")
    with engine.connect() as connection:
        assert connection.execute(select(tables["loan_numbers"])).first() is None
        assert connection.execute(select(tables["allocation_stage_events"])).first() is None
        assert connection.scalar(select(tables["los_summary"].c.assignee_user_id).where(
            tables["los_summary"].c.application_id == 1)) == 42
    with engine.begin() as connection:
        connection.execute(tables["credit_decisions"].delete().where(tables["credit_decisions"].c.application_id == 2))
    with pytest.raises(ValueError, match="final Credit approval"):
        service._credit_approved(_event(2))


def test_expiry_voids_unpaid_number_but_never_completed_payout(monkeypatch, tmp_path):
    from datetime import date
    engine, tables = _database(monkeypatch, tmp_path)
    monkeypatch.setattr(service.event_bus, "publish", lambda *args: None)
    monkeypatch.setattr(service, "publish_event", lambda *args: None)
    for app in (1, 2, 3):
        service._credit_approved(_event(app))
    with engine.begin() as connection:
        for app, status, payout in [(1, "Ready for Payout", {}), (2, "Completed", {"status": "SUCCESS"}),
                                    (3, "Ready for Payout", {"status": "PENDING"})]:
            connection.execute(tables["los_summary"].update().where(
                tables["los_summary"].c.application_id == app).values(stage="Disbursal", status=status))
            connection.execute(tables["post_sanction_workflow_state"].insert().values(
                application_id=app, sanction={"valid_until": "2026-12-10"}, payout=payout))
    assert service.void_expired_sanction_number(1, date(2026, 12, 13))["status"] == "VOID"
    assert service.void_expired_sanction_number(2, date(2026, 12, 13)) is None
    assert service.void_expired_sanction_number(3, date(2026, 12, 13)) is None
    with engine.connect() as connection:
        assert connection.scalar(select(tables["los_summary"].c.status).where(
            tables["los_summary"].c.application_id == 1)) == "Lapsed"


def test_personal_loan_skips_presanction_and_queues_one_sanction_assignment(monkeypatch, tmp_path):
    config = {"products": {"PERSONAL_EMPLOYEE": {"stages": [
        {"code": "Pre-Sanction", "steps": [{"label": "Conditions Review"}]},
        {"code": "Sanction", "entry_substage": "Sanction Decision"}],
        "credit_workspace": {"loan_number_format": "AF{YY}{SEQ:05d}"}}}}
    engine, tables = _database(monkeypatch, tmp_path, config)
    monkeypatch.setattr(service.event_bus, "publish", lambda *args: None)
    monkeypatch.setattr(service, "publish_event", lambda *args: None)
    first = service._credit_approved(_event(1))
    assert service._credit_approved(_event(1))["id"] == first["id"]
    with engine.connect() as connection:
        summary = connection.execute(select(tables["los_summary"]).where(
            tables["los_summary"].c.application_id == 1)).mappings().one()
        assert (summary["stage"], summary["sub_stage"], summary["assignee_user_id"]) == (
            "Sanction", "Sanction Decision", None)
        assert connection.scalar(select(tables["credit_workflow_state"].c.step_state).where(
            tables["credit_workflow_state"].c.application_id == 1)) == {"Conditions Review": "Skipped"}
        entry = connection.execute(select(tables["allocation_stage_events"])).mappings().one()
        assert (entry["stage_code"], entry["source_stage"], entry["result"]) == ("Sanction", "Credit", "PENDING")
        assert entry["application_id"] == 1 and entry["details"] == {"branch_id": 1}


def test_configured_valuation_route_retained_and_replay_does_not_clear_new_owner(monkeypatch, tmp_path):
    config = {"products": {"PERSONAL_EMPLOYEE": {"stages": [
        {"code": "Pre-Sanction", "entry_substage": "Valuation", "steps": [{"label": "Valuation"}]}],
        "credit_workspace": {"loan_number_format": "AF{YY}{SEQ:05d}"}}}}
    engine, tables = _database(monkeypatch, tmp_path, config)
    monkeypatch.setattr(service.event_bus, "publish", lambda *args: None)
    monkeypatch.setattr(service, "publish_event", lambda *args: None)
    first = service._credit_approved(_event(1))
    with engine.begin() as connection:
        connection.execute(tables["los_summary"].update().where(
            tables["los_summary"].c.application_id == 1).values(assignee_user_id=77))
    assert service._credit_approved(_event(1))["id"] == first["id"]
    with engine.connect() as connection:
        entry = connection.execute(select(tables["allocation_stage_events"])).mappings().one()
        assert (entry["stage_code"], entry["source_stage"]) == ("Pre-Sanction", "Credit")
        summary = connection.execute(select(tables["los_summary"]).where(
            tables["los_summary"].c.application_id == 1)).mappings().one()
        assert (summary["stage"], summary["sub_stage"], summary["assignee_user_id"]) == (
            "Pre-Sanction", "Valuation", 77)
