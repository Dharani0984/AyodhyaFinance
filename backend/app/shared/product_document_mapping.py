"""Resolve independently approved mapping revisions, with legacy mappings as fallback."""
from sqlalchemy import select


def mapping_revision(connection, table, product_code, sub_product_code, day=None, status="APPROVED"):
    revisions = table("product_document_mapping_revisions")
    query = select(revisions).where(
        revisions.c.product_code == product_code, revisions.c.sub_product_code == sub_product_code,
        revisions.c.status == status)
    if day is not None:
        query = query.where(revisions.c.effective_from <= day)
    return connection.execute(query.order_by(revisions.c.revision.desc()).limit(1)).mappings().one_or_none()


def mapped_document_rows(connection, table, product, day):
    """Return document specs including product-specific mandatory/review settings."""
    documents = table("document_checklist_versions")
    revision = mapping_revision(connection, table, product["product_code"], product["sub_product_code"], day)
    if revision is not None:
        items = {item["document_version_id"]: item for item in revision["items"]}
        rows = connection.execute(select(documents).where(documents.c.id.in_(items))).mappings().all()
        return [{**dict(row), "document_version_id": row["id"],
                 "mandatory": items[row["id"]]["mandatory"], "needs_review": items[row["id"]]["needs_review"],
                 "mapping_revision": revision["revision"]} for row in rows]
    mappings = table("product_document_mappings")
    rows = connection.execute(select(documents, mappings.c.needs_review.label("mapping_needs_review"))
        .select_from(mappings.join(documents, documents.c.id == mappings.c.document_version_id))
        .where(mappings.c.product_version_id == product["id"])).mappings().all()
    return [{**dict(row), "document_version_id": row["id"], "needs_review": row["mapping_needs_review"],
             "mapping_revision": None} for row in rows]
