"""Application timestamps use UTC. Branch calendars use India local wall time."""
from datetime import datetime, timedelta
from math import isfinite
from app.modules.masters.public import add_working_hours, working_hours_between

IST = timedelta(hours=5, minutes=30)


def application_clocks(case, history, queries, workflow, policies, now):
    end = case.get("submitted_at") or now
    start = case["created_at"]
    changes = sorted(history, key=lambda e: (e["created_at"], e["id"]))
    step = case["step"]
    step_start = max((e["created_at"] for e in changes if e["to_step"] == step
                      and e["from_step"] != step), default=start)
    current = next((s for s in workflow["steps"] if s["label"] == step), {})
    windows = []
    for event in changes:
        if event["action"] == "QUERY_PAUSED":
            window = event["details"]
            windows.append((datetime.fromisoformat(window["since"]), datetime.fromisoformat(window["until"])))
    active = [q["tat_paused_at"] for q in queries if q.get("tat_paused_at") and q["status"] != "CLEARED"]
    windows.extend((a, end) for a in active)

    def clock(begin, key):
        if case.get("submitted_at"):
            return {"status": "Completed", "stopped_at": end}
        try:
            hours = float((policies.get(key) or {}).get("value"))
            if not isfinite(hours) or hours <= 0:
                raise ValueError
        except (ValueError, TypeError):
            return {"status": "TAT policy required"}
        cursor = begin
        worked = 0
        branch = case["branch_id"]
        try:
            for left, right in sorted(windows):
                if left > cursor:
                    worked += working_hours_between(cursor + IST, min(end,left) + IST, branch)
                cursor = max(cursor, right)
            if cursor < end:
                worked += working_hours_between(cursor + IST, end + IST, branch)
            remaining = hours - worked
            due = add_working_hours(end + IST, remaining, branch) - IST if remaining > 0 else None
        except RuntimeError:
            return {"status": "Branch working hours required"}
        return {"status": "Paused (query)" if active else "Breached" if remaining <= 0 else "Running",
                "remaining_hours": round(remaining, 2), "warning": worked >= hours * .8,
                "due_at": due.isoformat() + "Z" if due and not active else None}

    return {"stage": clock(start, workflow.get("tat_policy_key") or "tat_application_hours"),
            "step": clock(step_start, current.get("tat_policy_key"))}
