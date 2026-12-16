"""Synthetic catalogue for disposable Playwright databases only."""
from datetime import date, datetime, time, timezone
import os
import re

from sqlalchemy import select
from app.shared.db import database, table


def prepare():
    if os.getenv("ENVIRONMENT") != "test" or os.getenv("LOS_E2E") != "1":
        raise RuntimeError("Disposable test databases only")
    for module in ("los", "product_policy", "masters"):
        url = database(module).url
        if url.host not in ("localhost", "127.0.0.1") or not re.fullmatch(
                r"ayodhya_e2e_[a-f0-9]{16}_(los|product_policy)", url.database or ""):
            raise RuntimeError("Expected an isolated test schema")
    from app.modules.masters.seed import seed
    seed()
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    code = "PERSONAL_EMPLOYEE"
    products, docs, links = (table("los", name) for name in (
        "product_versions", "document_checklist_versions", "product_document_mappings"))
    with database("los").begin() as db:
        product = dict(db.execute(select(products).where(products.c.product_code == code,
            products.c.sub_product_code == "STANDARD", products.c.version == 1)).mappings().one())
        product.pop("id")
        product.update(version=2, published_at=stamp, approval_status="APPROVED",
                       approved_at=stamp, decision_reason="Synthetic E2E product only")
        config = product["configuration"]
        config.update(policy_limits_pending=False, workflow_requirements_pending_business_approval=False)
        product["id"] = db.execute(products.insert().values(**product)).inserted_primary_key[0]
        for category in config["required_documents"]:
            doc_id = db.execute(docs.insert().values(document_type=category.upper(), version=101,
                name=category, mandatory=True, applicant_type="BORROWER", allowed_formats=["pdf","png"],
                max_size_mb=5, status="APPROVED", effective_from=date.today(), created_at=stamp,
                approved_at=stamp)).inserted_primary_key[0]
            db.execute(links.insert().values(product_version_id=product["id"],
                document_version_id=doc_id, created_at=stamp))
        db.execute(table("masters", "working_hours").insert().values(scope="BRANCH", branch_id=5,
            opens_at=time(9), closes_at=time(18), effective_from=date.today(), status="ACTIVE",
            needs_review=False, created_at=stamp, updated_at=stamp))
    with database("product_policy").begin() as db:
        snapshot = table("product_policy", "products")
        db.execute(snapshot.insert().values(**{k:v for k,v in product.items() if k in snapshot.c}))
        db.execute(table("product_policy", "policies").insert().values(product_code=code,
            policy_key="tat_application_hours", version=101, policy_value={"value": 16},
            description="E2E clock", status="APPROVED", effective_from=date.today(), approved_at=stamp))


if __name__ == "__main__":
    prepare()
