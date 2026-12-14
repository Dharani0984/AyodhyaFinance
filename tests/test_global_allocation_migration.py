import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from concurrent.futures import ThreadPoolExecutor

MIGRATION_PATH = Path(__file__).resolve().parents[1] / "backend/services/los/alembic/versions/0037_global_allocation.py"
spec = importlib.util.spec_from_file_location("global_allocation_migration", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MIGRATION)


def test_migration_removes_credit_allocation_step_and_preserves_case_and_cam_state():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE application_details (id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO application_details VALUES (91)"))
        connection.execute(text("CREATE TABLE workflow_master (id INTEGER PRIMARY KEY, configuration JSON)"))
        config = {"stages": [{"code": "Credit", "label": "Credit", "entry_substage": "Credit Allocation",
            "steps": [{"label": "Credit Allocation", "sort_order": 1}, {"label": "CAM (Credit Appraisal Memo)", "sort_order": 2}]}],
            "products": {"P1": {"stages": [{"code": "Credit", "label": "Credit", "steps": [
                {"label": "Credit Allocation", "sort_order": 1}, {"label": "CAM (Credit Appraisal Memo)", "sort_order": 2}]}]}}}
        connection.execute(text("INSERT INTO workflow_master VALUES (1, :config)"), {"config": __import__("json").dumps(config)})
        connection.execute(text("CREATE TABLE workflow_master_versions (revision INTEGER PRIMARY KEY, configuration JSON)"))
        connection.execute(text("INSERT INTO workflow_master_versions VALUES (1, :config)"), {"config": __import__("json").dumps(config)})
        connection.execute(text("CREATE TABLE los_summary (application_id INTEGER PRIMARY KEY, stage TEXT, sub_stage TEXT)"))
        connection.execute(text("INSERT INTO los_summary VALUES (91, 'Credit', 'Credit Allocation')"))
        connection.execute(text("CREATE TABLE credit_workflow_state (application_id INTEGER PRIMARY KEY, step_state JSON)"))
        connection.execute(text("INSERT INTO credit_workflow_state VALUES (91, :state)"), {"state": '{"Credit Allocation":"Completed","CAM (Credit Appraisal Memo)":""}'})
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
        stage_summary = connection.execute(text("SELECT sub_stage FROM los_summary WHERE application_id=91")).scalar_one()
        state = connection.execute(text("SELECT step_state FROM credit_workflow_state WHERE application_id=91")).scalar_one()
        assignment_rows = connection.execute(text("SELECT count(*) FROM allocation_assignments")).scalar_one()
    import json
    parsed = json.loads(state) if isinstance(state, str) else state
    assert stage_summary == "CAM (Credit Appraisal Memo)"
    assert "Credit Allocation" not in parsed
    assert parsed["CAM (Credit Appraisal Memo)"] == "In Progress"
    assert assignment_rows == 0


def test_migration_resumes_after_partial_ddl_and_preserves_existing_assignment():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE application_details (id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO application_details VALUES (92)"))
        # Simulate MySQL having committed the first table before a prior upgrade
        # stopped. Keep a row to prove recovery does not drop existing data.
        connection.execute(text("""CREATE TABLE allocation_assignments (
            id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL, stage_code VARCHAR(40) NOT NULL,
            team_id INTEGER NOT NULL, assigned_user_id INTEGER, assigned_at DATETIME NOT NULL,
            released_at DATETIME, status VARCHAR(16) NOT NULL DEFAULT 'OPEN',
            assignment_kind VARCHAR(24) NOT NULL DEFAULT 'AUTO', previous_owner_id INTEGER,
            source_event_id INTEGER, remarks VARCHAR(500)
        )"""))
        connection.execute(text("INSERT INTO allocation_assignments (id, application_id, stage_code, team_id, assigned_at) VALUES (1, 92, 'Credit', 3, CURRENT_TIMESTAMP)"))
        connection.execute(text("CREATE INDEX ix_allocation_assignments_workload ON allocation_assignments (assigned_user_id, status, stage_code)"))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
        preserved = connection.scalar(text("SELECT application_id FROM allocation_assignments WHERE id=1"))
        tables = set(inspect(connection).get_table_names())
        indexes = {item["name"] for item in inspect(connection).get_indexes("allocation_assignments")}

    assert preserved == 92
    assert {"allocation_assignments", "allocation_stage_events", "allocation_alerts"} <= tables
    assert {"ix_allocation_assignments_workload", "ix_allocation_assignments_case_stage"} <= indexes


def test_stage_entry_event_key_is_unique_under_parallel_requests(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'allocation-events.db'}", connect_args={"timeout": 30})
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE application_details (id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO application_details VALUES (5)"))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
    def add_event(_):
        try:
            with engine.begin() as connection:
                connection.execute(text("INSERT INTO allocation_stage_events (event_key,application_id,stage_code,created_at,result,details) VALUES ('5:Credit:entry',5,'Credit',CURRENT_TIMESTAMP,'PENDING','{}')"))
            return True
        except IntegrityError:
            return False
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(add_event, range(30)))
    with engine.connect() as connection:
        total = connection.execute(text("SELECT count(*) FROM allocation_stage_events WHERE event_key='5:Credit:entry'")).scalar_one()
    assert sum(results) == total == 1
