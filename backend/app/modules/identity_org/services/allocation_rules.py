"""Pure candidate filters and fair selection used by global allocation."""
from datetime import date, datetime
from decimal import Decimal


STAGE_BRANCH_ROLES = {
    "Application": {"SM", "BM"},
    "Pre-Ops": {"PREOPS"},
    "Credit": {"CREDIT", "CREDIT_ANALYST", "CREDIT_MANAGER"},
    "Pre-Sanction": {"PRESANCTION", "CREDIT", "CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"},
    "Sanction": {"SANCTION"},
    "Post-Ops": {"POSTOPS"},
    "Disbursal": {"DISBURSEMENT"},
    "QC": {"QC"},
}


def stage_role_matches(stage, roles):
    return bool(set(roles) & STAGE_BRANCH_ROLES.get(stage, set()))


def scope_matches(scope_type, scope_id, branch_id, region):
    if scope_type == "GLOBAL":
        return True
    if scope_type == "BRANCH":
        return branch_id is not None and str(scope_id) == str(branch_id)
    if scope_type == "REGION":
        return region is not None and str(scope_id) == str(region)
    return False


def select_stage_mapping(rows, branch_id, region):
    """Prefer branch, then region, then global; rows arrive newest first."""
    ranked = {"BRANCH": 3, "REGION": 2, "GLOBAL": 1}
    eligible = [row for row in rows if scope_matches(row["team_scope_type"],
        row["team_scope_id"], branch_id, region)]
    return max(eligible, key=lambda row: ranked[row["team_scope_type"]], default=None)


def candidate_is_available(candidate, on_date: date, excluded_user_ids=(), branch_id=None, region=None):
    if candidate.get("availability") == "INACTIVE" or candidate.get("status") != "ACTIVE":
        return False
    if candidate.get("user_status") != "active" or candidate.get("exit_date") and candidate["exit_date"] < on_date:
        return False
    if candidate.get("effective_from") and candidate["effective_from"] > on_date:
        return False
    if candidate.get("effective_to") and candidate["effective_to"] < on_date:
        return False
    if candidate.get("leave_from") and candidate["leave_from"] <= on_date and (
        candidate.get("leave_to") is None or candidate["leave_to"] >= on_date
    ):
        return False
    if candidate.get("availability") == "LEAVE" and not candidate.get("leave_from"):
        return False
    if branch_id is not None and not scope_matches(candidate.get("scope_type", "GLOBAL"), candidate.get("scope_id"), branch_id, region):
        return False
    if int(candidate.get("user_id") or 0) in {int(user) for user in excluded_user_ids}:
        return False
    return True


def choose_allocation_member(candidates, preferred_user_id=None, required_user_id=None):
    """Pick the least weighted load; preserve a valid previous owner on send-back."""
    available = [item for item in candidates if item.get("eligible", True)]
    if required_user_id is not None:
        return next((item for item in available if int(item["user_id"]) == int(required_user_id)), None)
    if preferred_user_id is not None:
        sticky = next((item for item in available if int(item["user_id"]) == int(preferred_user_id)), None)
        if sticky is not None:
            return sticky
    return min(available, key=lambda item: (
        Decimal(str(item.get("weighted_open_cases", 0))),
        item.get("last_assignment_at") or datetime.min,
        int(item["user_id"]),
    ), default=None)
