"""Deterministic financial calculations.

These are the numbers the system must NEVER delegate to an LLM. They are pure
functions, so we can pin exact expected values.
"""
import math

import pytest

from app.tools import finance_tools as ft


# --------------------------- EMI / amortization ---------------------------- #
def test_emi_zero_interest_is_simple_division():
    assert ft.calculate_emi(120000, 0, 12) == 10000.0


def test_emi_guards_invalid_input():
    assert ft.calculate_emi(0, 10, 12) == 0.0
    assert ft.calculate_emi(100000, 10, 0) == 0.0


def test_emi_known_value():
    # 5,00,000 @ 10.5% for 60 months -> ~10,747 (standard reducing balance).
    emi = ft.calculate_emi(500000, 10.5, 60)
    assert emi == pytest.approx(10746.5, abs=1.0)


def test_emi_increases_with_rate():
    low = ft.calculate_emi(500000, 8, 60)
    high = ft.calculate_emi(500000, 14, 60)
    assert high > low


def test_total_interest_positive():
    assert ft.total_interest(500000, 10.5, 60) > 0


def test_amortization_summary_shape():
    s = ft.amortization_summary(500000, 10.5, 60)
    assert set(s) == {"emi", "total_payment", "total_interest", "tenure_months"}
    assert s["total_payment"] == pytest.approx(s["emi"] * 60, abs=0.5)
    assert s["total_payment"] > 500000


# --------------------------- income analysis ------------------------------- #
def test_income_statistics_stable():
    s = ft.income_statistics([50000, 50000, 50000])
    assert s["mean"] == 50000 and s["std"] == 0.0 and s["volatility"] == 0.0
    assert s["count"] == 3


def test_income_statistics_empty():
    s = ft.income_statistics([])
    assert s["count"] == 0 and s["mean"] == 0.0


def test_income_statistics_volatility_nonzero():
    s = ft.income_statistics([40000, 60000, 20000, 80000])
    assert s["volatility"] > 0


@pytest.mark.parametrize(
    "vol,expected",
    [(0.05, "stable"), (0.14, "stable"), (0.2, "variable"), (0.34, "variable"), (0.5, "highly_variable")],
)
def test_classify_income_stability(vol, expected):
    assert ft.classify_income_stability(vol) == expected


# --------------------------- ratios & liquidity ---------------------------- #
def test_debt_to_income():
    assert ft.debt_to_income(20000, 100000) == 0.2
    assert ft.debt_to_income(5000, 0) == 0.0  # no divide-by-zero


def test_disposable_income():
    assert ft.disposable_income(100000, 40000, 20000) == 40000.0


def test_investable_surplus_never_negative():
    assert ft.investable_surplus(30000, 25000, 10000) == 0.0
    assert ft.investable_surplus(100000, 40000, 20000) == 40000.0


def test_emergency_fund_months():
    assert ft.emergency_fund_months(300000, 50000) == 6.0
    assert ft.emergency_fund_months(300000, 0) == 0.0


def test_balance_risk_levels():
    assert ft.balance_risk(1000, 5000, 2000)["level"] == "high"
    low = ft.balance_risk(100000, 1000, 1000)
    assert low["level"] == "low" and low["shortfall"] == 0.0


# --------------------------- insurance & SIP ------------------------------- #
def test_recommended_insurance_cover_scales_with_dependents():
    no_dep = ft.recommended_insurance_cover(1000000, 0)
    with_dep = ft.recommended_insurance_cover(1000000, 2)
    assert with_dep > no_dep
    assert ft.recommended_insurance_cover(1000000, 2, liabilities=500000) == with_dep + 500000


def test_sip_zero_return_is_sum_of_contributions():
    assert ft.sip_future_value(1000, 0, 1) == 12000.0


def test_sip_growth_exceeds_invested():
    invested = 5000 * 12 * 10
    fv = ft.sip_future_value(5000, 12, 10)
    assert fv > invested
    assert math.isfinite(fv)


# --------------------------- SIP scenarios & goals ------------------------- #
def test_sip_scenarios_ordered_by_return():
    s = ft.sip_scenarios(5000, 10)
    assert set(s) == {"low", "moderate", "high"}
    # Higher assumed return => larger projected value.
    assert s["low"]["projected_value"] < s["moderate"]["projected_value"] < s["high"]["projected_value"]
    # Invested amount is identical across scenarios; gain = projected - invested.
    assert s["low"]["invested"] == s["high"]["invested"] == 5000 * 12 * 10
    assert s["moderate"]["estimated_gain"] == pytest.approx(
        s["moderate"]["projected_value"] - s["moderate"]["invested"], abs=0.5
    )


def test_sip_scenarios_zero_capacity():
    s = ft.sip_scenarios(0, 10)
    assert all(v["projected_value"] == 0.0 and v["invested"] == 0.0 for v in s.values())


def test_required_monthly_sip_is_inverse_of_future_value():
    # Solving for the SIP that reaches a target, then projecting it, round-trips.
    target = 1_000_000
    monthly = ft.required_monthly_sip(target, 9, 15)
    assert monthly > 0
    assert ft.sip_future_value(monthly, 9, 15) == pytest.approx(target, rel=0.001)


def test_required_monthly_sip_zero_return_is_simple_division():
    assert ft.required_monthly_sip(120000, 0, 1) == 10000.0


def test_required_monthly_sip_guards_invalid_input():
    assert ft.required_monthly_sip(0, 9, 10) == 0.0
    assert ft.required_monthly_sip(100000, 9, 0) == 0.0


def test_plan_goal_on_track_and_short():
    # A contribution well above the requirement is on track with no shortfall.
    required = ft.required_monthly_sip(1_000_000, 9, 15)
    ample = ft.plan_goal(1_000_000, 15, 9, current_monthly=required + 1000)
    assert ample["on_track"] is True
    assert ample["monthly_shortfall"] == 0.0
    # A tiny contribution falls short; the shortfall closes the gap to `required`.
    short = ft.plan_goal(1_000_000, 15, 9, current_monthly=100)
    assert short["on_track"] is False
    assert short["required_monthly_sip"] == pytest.approx(required, rel=0.001)
    assert short["monthly_shortfall"] == pytest.approx(required - 100, abs=0.5)


# --------------------------- categorization -------------------------------- #
def test_categorize_expenses_skips_credits():
    txns = [
        {"amount": 1000, "category": "food", "transaction_type": "debit"},
        {"amount": 500, "category": "food", "transaction_type": "debit"},
        {"amount": 90000, "category": "salary", "transaction_type": "credit"},
        {"amount": 2000, "category": "rent", "transaction_type": "debit"},
    ]
    totals = ft.categorize_expenses(txns)
    assert "salary" not in totals            # credits excluded
    assert totals["food"] == 1500
    assert totals["rent"] == 2000
    # sorted descending by amount
    assert list(totals) == ["rent", "food"]


# --------------------------- expense breakdown ----------------------------- #
def test_expense_breakdown_shares_sum_and_ranking():
    b = ft.expense_breakdown({"rent": 20000, "food": 8000, "travel": 2000})
    assert b["total"] == 30000
    assert b["category_count"] == 3
    # Ranked descending; the biggest category leads and its share is reported.
    assert [c["category"] for c in b["top_categories"]] == ["rent", "food", "travel"]
    assert b["top_share"] == b["top_categories"][0]["share"]
    assert b["top_categories"][0]["share"] == pytest.approx(20000 / 30000, abs=0.001)
    # Shares are fractions of the total (allow rounding slack).
    assert sum(c["share"] for c in b["top_categories"]) == pytest.approx(1.0, abs=0.01)


def test_expense_breakdown_top_n_caps_list():
    totals = {f"cat{i}": (10 - i) * 100 for i in range(8)}  # 8 categories
    b = ft.expense_breakdown(totals, top_n=3)
    assert len(b["top_categories"]) == 3
    assert b["category_count"] == 8  # count reflects all categories, not just top_n


def test_expense_breakdown_empty_is_safe():
    b = ft.expense_breakdown({})
    assert b["total"] == 0 and b["top_categories"] == [] and b["top_share"] == 0.0


# --------------------------- prepayment / what-if -------------------------- #
def test_amortize_base_matches_analytic_summary():
    # With no extra payment the month-by-month result equals the closed-form one.
    base = ft.amortize_with_extra(500000, 10.5, 60, 0.0)
    summ = ft.amortization_summary(500000, 10.5, 60)
    assert base["emi"] == summ["emi"]
    assert base["payoff_months"] == 60
    assert base["total_interest"] == pytest.approx(summ["total_interest"], abs=0.5)
    assert base["feasible"] is True


def test_amortize_extra_reduces_tenure_and_interest():
    base = ft.amortize_with_extra(500000, 10.5, 60, 0.0)
    extra = ft.amortize_with_extra(500000, 10.5, 60, 5000.0)
    assert extra["payoff_months"] < base["payoff_months"]
    assert extra["total_interest"] < base["total_interest"]
    assert extra["monthly_payment"] == pytest.approx(base["emi"] + 5000, abs=0.5)


def test_amortize_zero_interest_prepayment():
    # 120000 over 12 months at 0% = 10000 EMI; +2000/mo clears it faster, no interest.
    res = ft.amortize_with_extra(120000, 0, 12, 2000.0)
    assert res["total_interest"] == 0.0
    assert res["payoff_months"] == 10  # 120000 / 12000 per month
    assert res["total_payment"] == pytest.approx(120000, abs=0.5)


def test_amortize_guards_invalid_input():
    res = ft.amortize_with_extra(0, 10, 12, 1000)
    assert res["payoff_months"] == 12 and res["emi"] == 0.0


def test_alternative_repayments_shape_and_savings():
    out = ft.alternative_repayments(500000, 10.5, 60)
    assert set(out) == {"base", "alternatives"}
    assert out["base"]["payoff_months"] == 60
    # Default: two extra-EMI scenarios + one refinance scenario.
    types = [a["type"] for a in out["alternatives"]]
    assert types.count("extra_emi") == 2
    assert types.count("rate_reduction") == 1
    for alt in out["alternatives"]:
        assert alt["interest_saved"] > 0        # every strategy saves interest
        assert alt["feasible"] is True
    extra = [a for a in out["alternatives"] if a["type"] == "extra_emi"]
    assert all(a["months_saved"] > 0 for a in extra)
    refi = [a for a in out["alternatives"] if a["type"] == "rate_reduction"][0]
    assert refi["new_rate"] == pytest.approx(9.5, abs=0.01)
    assert refi["emi_reduction"] > 0
