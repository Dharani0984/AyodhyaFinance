"""Read-only development/test document-pack diagnostic CLI."""
from __future__ import annotations

import json
import os
import sys

from sqlalchemy import select

from app.modules.documents.api.router import _condition_matches
from app.modules.documents.services.pack_diagnostics import build_pack_diagnostics
from app.modules.los.public import load_document_context
from app.shared.db import database, table


ALLOWED_ENVIRONMENTS = {"dev", "development", "test", "testing"}


def diagnose(application_id: int) -> dict:
    environment = os.getenv("ENVIRONMENT", "production").strip().lower()
    if environment not in ALLOWED_ENVIRONMENTS:
        raise RuntimeError("This diagnostic is available only when ENVIRONMENT is development or test.")
    context = load_document_context(application_id, None)
    target = table("documents", "template_versions")
    with database("documents").connect() as connection:
        rows = connection.execute(select(target).where(
            target.c.stage == "PRE_DISBURSAL", target.c.language == "EN",
            target.c.product_code.in_([context.get("product_code", ""), "*"]),
            target.c.approval_status == "APPROVED", target.c.include_in_pack.is_(True),
        ).order_by(target.c.sort_order)).mappings().all()
        saved = connection.execute(select(table("documents", "application_template_values").c.values_json).where(
            table("documents", "application_template_values").c.application_id == application_id)).all()
    templates = [dict(row) for row in rows]
    templates = [row for row in templates if _condition_matches(row.get("condition_json") or {}, context)]
    template_values = dict(context.get("template_values") or {})
    for (values,) in saved:
        template_values.update(values or {})
    return build_pack_diagnostics(application_id, context, templates, template_values=template_values,
        has_custom_values=bool(saved))


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if len(arguments) != 1:
        print("Usage: python -m ayodhya.diagnose_case <application_id>", file=sys.stderr)
        return 2
    try:
        application_id = int(arguments[0])
        if application_id < 1:
            raise ValueError
        print(json.dumps(diagnose(application_id), indent=2, ensure_ascii=False, default=str))
        return 0
    except (ValueError, LookupError, PermissionError, RuntimeError) as exc:
        print(f"Diagnostic failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
