"""Pure candidate filters and fair selection used by global allocation."""
from datetime import date, datetime
from decimal import Decimal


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
    if candidate.get("scope_type") == "BRANCH" and branch_id is not None and int(candidate.get("scope_id") or 0) != int(branch_id):
        return False
    if candidate.get("scope_type") == "REGION" and region is not None and str(candidate.get("scope_id")) != str(region):
        return False
    if int(candidate.get("user_id") or 0) in {int(user) for user in excluded_user_ids}:
        return False
    return True


def choose_allocation_member(candidates, preferred_user_id=None):
    """Pick the least weighted load; preserve a valid previous owner on send-back."""
    available = [item for item in candidates if item.get("eligible", True)]
    if preferred_user_id is not None:
        sticky = next((item for item in available if int(item["user_id"]) == int(preferred_user_id)), None)
        if sticky is not None:
            return sticky
    return min(available, key=lambda item: (
        Decimal(str(item.get("weighted_open_cases", 0))),
        item.get("last_assignment_at") or datetime.min,
        int(item["user_id"]),
    ), default=None)
