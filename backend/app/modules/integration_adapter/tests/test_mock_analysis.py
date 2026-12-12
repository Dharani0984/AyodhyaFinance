from decimal import Decimal

import pytest

from app.modules.integration_adapter import public as adapter
from app.modules.integration_adapter.public import analyze_bank_statement, analyze_bureau, check_negative_list


def test_mock_bank_statement_summary_aggregates_salary_bounces_and_emi():
    result = analyze_bank_statement({
        "transactions": [
            {"date": "2026-12-01", "type": "CREDIT", "amount": 50000, "salary": True},
            {"date": "2026-12-05", "type": "DEBIT", "amount": 12000, "narration": "HOME EMI"},
            {"date": "2026-12-06", "type": "DEBIT", "amount": 1500, "bounce": True},
        ],
        "monthly_balances": [{"closing_balance": 10000}, {"closing_balance": 20000}],
    })
    assert result["mode"] == "MOCK"
    assert result["salary_credit_months"] == 1
    assert result["bounce_count"] == 1
    assert Decimal(result["emi_ecs_total"]) == Decimal("12000")
    assert Decimal(result["average_balance"]) == Decimal("15000")


def test_mock_bureau_adapter_preserves_preops_summary():
    result = analyze_bureau({"score": 710, "active_loans": [{"emi": 1000}], "written_off": False})
    assert result["score"] == 710
    assert result["active_loans"] == [{"emi": 1000}]
    assert result["settled"] is False


def test_empty_negative_list_passes_without_match(monkeypatch):
    monkeypatch.delenv("INTEGRATION_ADAPTER_DATABASE_URL", raising=False)
    assert check_negative_list({"pan": "ABCDE1234F", "mobile": "9876543210"}) == {
        "mode": "MOCK", "matched": False, "matches": []
    }


@pytest.mark.parametrize("outcome,expected", [("pass", "PASS"), ("refer", "REFER"), ("fail", "FAIL"),
                                                ("mismatch", "MISMATCH"), ("failure", "FAILED"),
                                                ("timeout", "TIMEOUT"), ("retry", "RETRY")])
def test_bureau_selectable_outcomes(outcome, expected):
    result = adapter.pull_credit_bureau({"idempotency_key": "case-1"}, outcome=outcome)
    assert result["status"] == expected
    assert result["active_loans"] is not None


def test_kyc_outcomes_and_call_log_masking():
    adapter.verify_pan({"pan": "ABCDE1234F", "name": "Dharani Kumar", "idempotency_key": "case-pan"})
    result = adapter.verify_aadhaar({"aadhaar_last_four": "1234", "idempotency_key": "case-aad"})
    assert result["aadhaar_last_four"] == "1234"
    calls = adapter._memory_call_log[-2:]
    assert calls[0]["request_masked"]["pan"] == "AXXXXXX34F"
    assert calls[0]["request_masked"]["name"] == "D***"
    assert calls[1]["request_masked"]["aadhaar_last_four"] == "XXXX-XXXX-1234"
    assert "123456789012" not in str(calls)


def test_provider_circuit_opens_after_configured_failure(monkeypatch):
    adapter.reset_circuit_breakers()
    monkeypatch.setenv("INTEGRATION_CREDIT_BUREAU_CIRCUIT_THRESHOLD", "1")
    monkeypatch.setenv("INTEGRATION_CREDIT_BUREAU_CIRCUIT_COOLDOWN_SECONDS", "30")
    assert adapter.pull_credit_bureau({"idempotency_key": "case-fail"}, outcome="failure")["status"] == "FAILED"
    with pytest.raises(RuntimeError, match="circuit is open"):
        adapter.pull_credit_bureau({"idempotency_key": "case-blocked"}, outcome="pass")
    adapter.reset_circuit_breakers()
