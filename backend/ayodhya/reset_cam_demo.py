"""Explicitly reset only the saved CAM draft for a named local demo case."""
import argparse
import os

from sqlalchemy import func, select

from app.shared.db import database, table


def reset_cam_demo(application_number: str, *, confirm: bool) -> int:
    environment = os.getenv("ENVIRONMENT", "development").strip().lower()
    if environment not in {"development", "dev", "test", "testing"}:
        raise RuntimeError("Demo CAM reset is disabled outside development and test")

    cases = table("los", "application_details")
    heads = table("los", "credit_appraisal_draft_heads")
    tabs = table("los", "credit_appraisal_tab_drafts")
    legacy = table("los", "credit_appraisal_drafts")
    with database("los").begin() as connection:
        case = connection.execute(select(cases.c.id, cases.c.application_number).where(
            cases.c.application_number == application_number)).mappings().one_or_none()
        if not case:
            raise LookupError(f"Demo case not found: {application_number}")
        application_id = case["id"]
        tab_count = connection.scalar(select(func.count()).select_from(tabs).where(
            tabs.c.application_id == application_id)) or 0
        has_head = connection.scalar(select(heads.c.application_id).where(
            heads.c.application_id == application_id)) is not None
        has_legacy = connection.scalar(select(legacy.c.application_id).where(
            legacy.c.application_id == application_id)) is not None
        print(f"Case: {case['application_number']} (id {application_id})")
        print(f"Would remove: {tab_count} saved versioned CAM tab row(s), draft version head={has_head}, legacy draft={has_legacy}.")
        print("Keeps the application, submitted CAM/PDF history, audit, decisions, and loan data.")
        if not confirm:
            print("Preview only. Re-run scripts\\reset-demo.ps1 -ConfirmReset to remove this saved draft.")
            return 0
        connection.execute(tabs.delete().where(tabs.c.application_id == application_id))
        connection.execute(heads.delete().where(heads.c.application_id == application_id))
        connection.execute(legacy.delete().where(legacy.c.application_id == application_id))
    print("Saved CAM draft reset complete.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("application_number")
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    reset_cam_demo(args.application_number, confirm=args.confirm)


if __name__ == "__main__":
    main()
