from datetime import date, timedelta

from app.modules.los.services.allocation_ui_rules import (
    candidate_is_eligible, choose_balanced_member, member_availability,
    reassignment_reason_required,
    visible_team_ids,
)


def test_candidate_must_belong_to_stage_team_and_be_available_in_scope_and_under_capacity():
    member={"team_id":2,"user_id":9,"scope_type":"BRANCH","scope_id":1,
        "availability":"ACTIVE","capacity_cap":5,"leave_from":None,"leave_to":None}
    assert candidate_is_eligible(member,2,1,"North",set(),{9:4})[0]
    assert not candidate_is_eligible(member,3,1,"North",set(),{9:0})[0]
    assert not candidate_is_eligible(member,2,2,"North",set(),{9:0})[0]
    assert not candidate_is_eligible(member,2,1,"North",{9},{9:0})[0]
    assert not candidate_is_eligible(member,2,1,"North",set(),{9:5})[0]


def test_member_leave_dates_block_only_the_effective_leave_window():
    today=date(2026,12,14)
    member={"availability":"LEAVE","leave_from":today+timedelta(days=1),"leave_to":today+timedelta(days=4)}
    assert member_availability(member,today)=="Available"
    member["leave_from"]=today-timedelta(days=1)
    assert member_availability(member,today)=="On leave"
    member["leave_to"]=today-timedelta(days=1)
    assert member_availability(member,today)=="Available"


def test_reassignment_requires_reason_and_bulk_balance_uses_open_case_count():
    assert reassignment_reason_required(1,2,"")
    assert not reassignment_reason_required(1,2,"Approved workload rebalance")
    assert not reassignment_reason_required(None,2,None)
    candidates=[{"user_id":1,"open_cases":10,"name":"A"},{"user_id":2,"open_cases":10,"name":"B"},{"user_id":3,"open_cases":0,"name":"C"}]
    assert choose_balanced_member(candidates)["user_id"]==3
    counts=[10,10,0]
    for _ in range(30):
        selected=min(range(3),key=lambda i:(counts[i],i))
        counts[selected]+=1
    assert max(counts)-min(counts)<=1


def test_team_manager_scope_is_own_teams_and_super_admin_scope_is_global():
    assert visible_team_ids({"PREOPS"},{2},{2})=={2}
    assert visible_team_ids({"PREOPS"},{2},{3})=={2,3}
    assert visible_team_ids({"SUPER_ADMIN"},{2},{3}) is None

