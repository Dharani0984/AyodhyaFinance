from datetime import datetime, timedelta
from contextlib import nullcontext

from app.modules.los.services import application_clock
from app.modules.masters.services import calendar_service


def test_working_clock_skips_closed_days_and_merges_query_pauses(monkeypatch):
    # Friday working hours, Monday holiday, Tuesday working hours.
    monkeypatch.setattr(calendar_service, "database", lambda _: type("DB", (), {"connect": lambda _: nullcontext(None)})())
    monkeypatch.setattr(calendar_service, "is_working_day", lambda day, _: day.weekday() < 5 and day.day != 19)
    monkeypatch.setattr(calendar_service, "_working_window", lambda *_: (datetime.strptime("09:00", "%H:%M").time(),
                                                                           datetime.strptime("18:00", "%H:%M").time()))
    start = datetime(2026, 1, 16, 10, 30)  # 16:00 IST
    end = datetime(2026, 1, 20, 5, 30)  # 11:00 IST
    case = {"created_at": start, "step": "Application Entry", "branch_id": 5}
    workflow = {"tat_policy_key": "tat", "steps": [{"label": case["step"], "tat_policy_key": "tat"}]}
    policy = {"tat": {"value": 5}}
    assert calendar_service.working_hours_between(start+application_clock.IST, end+application_clock.IST, 5) == 4
    history = [{"id": 1, "action": "QUERY_PAUSED", "created_at": end, "from_step": case["step"],
                "to_step": case["step"], "details": {"since": (start+timedelta(hours=1)).isoformat(),
                                                      "until": (start+timedelta(hours=2)).isoformat()}}]
    active = [{"status": "RESPONDED", "tat_paused_at": start+timedelta(hours=1, minutes=30)}]
    paused = application_clock.application_clocks(case, history, active, workflow, policy, end)
    assert paused["stage"]["status"] == "Paused (query)"
    assert paused["stage"]["remaining_hours"] == 4
    resumed = application_clock.application_clocks(case, history, [], workflow, policy, end)
    assert resumed["stage"]["remaining_hours"] == 2
    assert resumed["stage"]["due_at"] == "2026-01-20T07:30:00Z"
    warning = application_clock.application_clocks(case, [], [], workflow, policy, end)
    assert warning["stage"]["warning"] is True
    breached = application_clock.application_clocks(case, [], [], workflow, policy, end+timedelta(hours=2))
    assert breached["stage"]["status"] == "Breached"
    assert breached["stage"]["remaining_hours"] == -1
    complete = application_clock.application_clocks({**case, "submitted_at": end}, [], [], workflow, policy, end)
    assert complete["stage"]["status"] == "Completed"
    assert complete["step"]["status"] == "Completed"


def test_missing_policy_does_not_invent_a_deadline():
    case = {"created_at": datetime(2026, 1, 16), "step": "Application Entry", "branch_id": 5}
    clocks = application_clock.application_clocks(case, [], [], {"steps": []}, {}, case["created_at"])
    assert clocks["stage"]["status"] == "TAT policy required"
