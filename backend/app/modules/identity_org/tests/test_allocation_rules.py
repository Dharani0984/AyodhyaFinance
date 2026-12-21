from datetime import date, datetime, timedelta
from threading import Lock
from concurrent.futures import ThreadPoolExecutor

from app.modules.identity_org.services.allocation_rules import candidate_is_available, choose_allocation_member


def test_weighted_fairness_balances_thirty_new_cases_from_uneven_starting_load():
    people = [
        {"user_id": 1, "weighted_open_cases": 10, "capacity_cap": 100, "last_assignment_at": datetime(2026, 1, 1)},
        {"user_id": 2, "weighted_open_cases": 10, "capacity_cap": 100, "last_assignment_at": datetime(2026, 1, 2)},
        {"user_id": 3, "weighted_open_cases": 0, "capacity_cap": 100, "last_assignment_at": None},
    ]
    stamp = datetime(2026, 12, 1)
    for _ in range(30):
        picked = choose_allocation_member(people)
        assert picked
        picked["weighted_open_cases"] += 1
        stamp += timedelta(seconds=1)
        picked["last_assignment_at"] = stamp
    assert [person["weighted_open_cases"] for person in people] == [17, 17, 16]


def test_leave_exit_scope_conflict_and_capacity_filtering():
    base = {"user_id": 9, "status": "ACTIVE", "user_status": "active", "availability": "ACTIVE",
            "scope_type": "BRANCH", "scope_id": 1, "effective_from": date(2026, 1, 1)}
    assert not candidate_is_available(base | {"leave_from": date(2026, 12, 1), "leave_to": date(2026, 12, 20)}, date(2026, 12, 14), branch_id=1)
    assert not candidate_is_available(base | {"exit_date": date(2026, 12, 13)}, date(2026, 12, 14), branch_id=1)
    assert not candidate_is_available(base, date(2026, 12, 14), excluded_user_ids={9}, branch_id=1)
    assert not candidate_is_available(base | {"scope_id": 2}, date(2026, 12, 14), branch_id=1)
    assert candidate_is_available(base, date(2026, 12, 14), branch_id=1)
    candidates = [{"user_id": 9, "eligible": False, "weighted_open_cases": 0}]
    assert choose_allocation_member(candidates) is None


def test_send_back_prefers_previous_available_owner_and_tie_uses_oldest_assignment():
    candidates = [
        {"user_id": 1, "eligible": True, "weighted_open_cases": 2, "last_assignment_at": datetime(2026, 12, 1)},
        {"user_id": 2, "eligible": True, "weighted_open_cases": 2, "last_assignment_at": datetime(2026, 12, 2)},
    ]
    assert choose_allocation_member(candidates, preferred_user_id=2)["user_id"] == 2
    assert choose_allocation_member(candidates)["user_id"] == 1


def test_concurrent_selection_under_capacity_reservation_lock_has_no_duplicate_capacity_slot():
    # Mirrors the row-lock reservation boundary: selection and capacity increment
    # happen in one critical section while different requests contend for one slot.
    lock = Lock()
    state = {"load": 0, "cap": 3, "assigned": []}
    def reserve(case_id):
        with lock:
            candidates = [{"user_id": 1, "eligible": state["load"] < state["cap"],
                           "weighted_open_cases": state["load"]}]
            chosen = choose_allocation_member(candidates)
            if not chosen:
                return None
            state["load"] += 1
            state["assigned"].append(case_id)
            return chosen["user_id"]
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(reserve, range(20)))
    assert sum(value is not None for value in results) == 3
    assert len(state["assigned"]) == len(set(state["assigned"])) == 3


def test_stage_mapping_is_branch_first_then_region_and_global():
    from app.modules.identity_org.services.allocation_rules import select_stage_mapping
    rows = [
        {"team_scope_type": "GLOBAL", "team_scope_id": None, "team_id": 1},
        {"team_scope_type": "REGION", "team_scope_id": 7, "team_id": 2},
        {"team_scope_type": "BRANCH", "team_scope_id": 5, "team_id": 3},
        {"team_scope_type": "BRANCH", "team_scope_id": 6, "team_id": 4},
    ]
    assert select_stage_mapping(rows, 5, "7")["team_id"] == 3
    assert select_stage_mapping(rows, 6, "7")["team_id"] == 4
    assert select_stage_mapping(rows, 9, "7")["team_id"] == 2
    assert select_stage_mapping(rows, 9, "8")["team_id"] == 1
    assert select_stage_mapping(rows[2:], 9, "8") is None


def test_missing_region_cannot_match_region_member():
    candidate = {"user_id": 9, "status": "ACTIVE", "user_status": "active",
                 "availability": "ACTIVE", "scope_type": "REGION", "scope_id": 1}
    assert not candidate_is_available(candidate, date(2026, 12, 17), branch_id=5, region=None)


def test_allocation_branch_role_matches_stage():
    from app.modules.identity_org.services.allocation_rules import stage_role_matches
    assert stage_role_matches("Pre-Ops", {"PREOPS"})
    assert not stage_role_matches("Pre-Ops", {"BM"})
    assert stage_role_matches("Credit", {"CREDIT_ANALYST"})
    assert not stage_role_matches("QC", {"POSTOPS"})

def test_pinned_owner_never_falls_back_to_a_different_employee():
    candidates = [
        {"user_id": 1, "eligible": True, "weighted_open_cases": 9},
        {"user_id": 2, "eligible": True, "weighted_open_cases": 0},
    ]
    assert choose_allocation_member(candidates, required_user_id=1)["user_id"] == 1
    candidates[0]["eligible"] = False
    assert choose_allocation_member(candidates, required_user_id=1) is None
    assert choose_allocation_member(candidates, required_user_id=3) is None
