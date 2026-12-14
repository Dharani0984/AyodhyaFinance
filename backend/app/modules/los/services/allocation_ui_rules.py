"""Small pure rules used by manual allocation endpoints and their tests."""
from datetime import date


def member_availability(member, today=None):
    today = today or date.today()
    availability = member.get("availability")
    if availability == "INACTIVE":
        return "Unavailable"
    leave_from, leave_to = member.get("leave_from"), member.get("leave_to")
    if leave_from and leave_from <= today and (leave_to is None or leave_to >= today):
        return "On leave"
    if availability == "LEAVE" and leave_to is None:
        return "On leave"
    return "Available"


def candidate_is_eligible(member, team_id, branch_id, branch_region, conflicts, workload, today=None):
    if int(member["team_id"]) != int(team_id):
        return False, "This member belongs to another team."
    user_id = int(member["user_id"])
    if user_id in conflicts:
        return False, "This person has a conflict on this case."
    if member_availability(member, today) != "Available":
        return False, "This person is not available today."
    scope_type, scope_id = member.get("scope_type") or "GLOBAL", member.get("scope_id")
    if scope_type == "BRANCH" and int(scope_id or 0) != int(branch_id):
        return False, "This person is outside the case branch scope."
    if scope_type == "REGION" and str(scope_id) != str(branch_region):
        return False, "This person is outside the case region scope."
    if float(workload.get(user_id, 0)) >= int(member["capacity_cap"]):
        return False, "This person has reached capacity."
    return True, ""


def reassignment_reason_required(old_user_id, new_user_id, reason):
    return old_user_id is not None and old_user_id != new_user_id and not (reason or "").strip()


def choose_balanced_member(candidates):
    return min(candidates, key=lambda item: (int(item.get("open_cases", 0)),
        item.get("last_assignment_at") is not None, item.get("last_assignment_at"),
        str(item.get("name", "")).casefold())) if candidates else None


def visible_team_ids(role_codes, manager_team_ids, manager_membership_team_ids):
    if "SUPER_ADMIN" in {str(role).upper() for role in (role_codes or ())}:
        return None
    return set(manager_team_ids or ()) | set(manager_membership_team_ids or ())
