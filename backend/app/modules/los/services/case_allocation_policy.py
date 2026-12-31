"""Local role-based processing; assignment continues to record workload."""
import os


def case_allocation_required() -> bool:
    """Only explicitly configured local/test environments can relax allocation.

    Missing or unknown configuration and hosted environments fail closed.
    Branch scope, action roles and independent approval checks are separate.
    """
    environment = os.getenv("ENVIRONMENT", "").strip().lower()
    if environment not in {"local", "dev", "development", "test", "testing"}:
        return True
    return os.getenv("LOS_REQUIRE_CASE_ALLOCATION", "true").strip().lower() != "false"
