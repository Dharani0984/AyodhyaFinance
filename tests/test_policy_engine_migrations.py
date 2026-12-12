from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_policy_snapshot_migration_copies_catalog_without_dropping_source(tmp_path, monkeypatch):
    los_path, policy_path = tmp_path / "los.db", tmp_path / "product-policy.db"
    los = create_engine(f"sqlite:///{los_path}")
    with los.begin() as connection:
        connection.execute(text("CREATE TABLE product_versions (id INTEGER PRIMARY KEY, product_code TEXT, sub_product_code TEXT, version INTEGER, product_name TEXT, category TEXT, rate_min_pa NUMERIC, rate_max_pa NUMERIC, interest_min_per_100_month NUMERIC, interest_max_per_100_month NUMERIC, amount_min NUMERIC, amount_max NUMERIC, tenure_min INTEGER, tenure_max INTEGER, tenure_unit TEXT, tenure_type TEXT, repayment_type TEXT, approval_status TEXT, effective_from DATE, effective_to DATE, is_active BOOLEAN, configuration JSON)"))
        connection.execute(text("INSERT INTO product_versions VALUES (1,'PERSONAL_EMPLOYEE','STANDARD',1,'Personal Loan','UNSECURED',20,36,1.67,3,10000,500000,6,60,'MONTHS','FIXED_RANGE','EMI','APPROVED','2026-01-01',NULL,1,'{}')"))
        connection.execute(text("CREATE TABLE charge_versions (id INTEGER PRIMARY KEY, charge_code TEXT, version INTEGER, name TEXT, calc_type TEXT, value NUMERIC, gst_applicable BOOLEAN, gst_inclusive BOOLEAN, payable_stage TEXT, refundable BOOLEAN, max_cap NUMERIC, rules JSON, status TEXT, effective_from DATE, effective_to DATE)"))
        connection.execute(text("CREATE TABLE product_charge_mappings (product_version_id INTEGER, charge_version_id INTEGER, is_applicable BOOLEAN)"))
        connection.execute(text("CREATE TABLE policy_master (id INTEGER PRIMARY KEY, product_code TEXT, policy_key TEXT, version INTEGER, policy_value JSON, description TEXT, status TEXT, effective_from DATE, effective_to DATE, created_by INTEGER, approved_by INTEGER, approved_at DATETIME)"))
        connection.execute(text("INSERT INTO charge_versions VALUES (2,'GST_RATE',1,'GST','PERCENT',18,0,0,'DISBURSAL_DEDUCTION',0,NULL,'{}','APPROVED','2026-01-01',NULL)"))
        connection.execute(text("INSERT INTO product_charge_mappings VALUES (1,2,1)"))
        connection.execute(text("INSERT INTO policy_master VALUES (3,'PERSONAL_EMPLOYEE','foir_max_pct',1,'50','FOIR cap','APPROVED','2026-01-01',NULL,1,2,'2026-01-02')"))
    monkeypatch.setenv("LOS_DATABASE_URL", f"sqlite:///{los_path}")
    monkeypatch.setenv("PRODUCT_POLICY_DATABASE_URL", f"sqlite:///{policy_path}")
    command.upgrade(Config("backend/app/modules/product_policy/alembic.ini"), "head")
    target = create_engine(f"sqlite:///{policy_path}")
    with target.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM product_policy_products")).scalar_one() == 1
        assert connection.execute(text("SELECT count(*) FROM product_policy_charges")).scalar_one() == 1
        assert connection.execute(text("SELECT count(*) FROM product_policy_charge_mappings")).scalar_one() == 1
        assert connection.execute(text("SELECT count(*) FROM product_policy_policies")).scalar_one() == 1
        assert connection.execute(text("SELECT payable_stage FROM product_policy_charges WHERE id=2")).scalar_one() == "DISBURSAL_DEDUCTION"
    with los.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM product_versions")).scalar_one() == 1
