"""Deterministic financial calculations.

Pure functions with no side effects and no DB access — trivially unit-testable.
The LLM must never perform these computations; it may only explain the results.
"""
from __future__ import annotations

import math
import statistics
from typing import Dict, List, Sequence


def calculate_emi(principal: float, annual_rate: float, tenure_months: int) -> float:
    """Standard reducing-balance EMI.

    E = P * r * (1+r)^n / ((1+r)^n - 1),  r = monthly interest rate.
    """
    if tenure_months <= 0 or principal <= 0:
        return 0.0
    r = (annual_rate / 12.0) / 100.0
    if r == 0:
        return round(principal / tenure_months, 2)
    factor = (1 + r) ** tenure_months
    emi = principal * r * factor / (factor - 1)
    return round(emi, 2)


def total_interest(principal: float, annual_rate: float, tenure_months: int) -> float:
    emi = calculate_emi(principal, annual_rate, tenure_months)
    return round(emi * tenure_months - principal, 2)


def amortization_summary(principal: float, annual_rate: float, tenure_months: int) -> dict:
    emi = calculate_emi(principal, annual_rate, tenure_months)
    return {
        "emi": emi,
        "total_payment": round(emi * tenure_months, 2),
        "total_interest": total_interest(principal, annual_rate, tenure_months),
        "tenure_months": tenure_months,
    }


def amortization_split(
    principal: float, annual_rate: float, tenure_months: int, instalment_no: int
) -> Dict[str, float]:
    """Principal/interest split of the ``instalment_no``-th EMI (1-based).

    Reducing-balance schedule: interest = opening balance × monthly rate, and the
    rest of the EMI repays principal. Returns ``{"principal", "interest",
    "opening_balance", "closing_balance"}``. An EMI is never treated as pure
    principal.
    """
    emi = calculate_emi(principal, annual_rate, tenure_months)
    r = (annual_rate / 12.0) / 100.0
    balance = float(principal)
    n = max(1, min(int(instalment_no), tenure_months))
    interest = principal_part = 0.0
    opening = balance
    for _ in range(n):
        opening = balance
        interest = round(opening * r, 2)
        principal_part = round(min(emi - interest, opening), 2)
        balance = round(opening - principal_part, 2)
    return {
        "principal": principal_part,
        "interest": interest,
        "opening_balance": round(opening, 2),
        "closing_balance": max(0.0, balance),
    }


def income_statistics(incomes: Sequence[float]) -> Dict[str, float]:
    """Mean/median/min/max/std and volatility (coefficient of variation)."""
    values = [float(x) for x in incomes if x is not None]
    if not values:
        return {
            "mean": 0.0, "median": 0.0, "min": 0.0, "max": 0.0,
            "std": 0.0, "volatility": 0.0, "count": 0,
        }
    mean = statistics.fmean(values)
    std = statistics.pstdev(values) if len(values) > 1 else 0.0
    volatility = (std / mean) if mean else 0.0
    return {
        "mean": round(mean, 2),
        "median": round(statistics.median(values), 2),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "std": round(std, 2),
        "volatility": round(volatility, 3),
        "count": len(values),
    }


def classify_income_stability(volatility: float) -> str:
    if volatility < 0.15:
        return "stable"
    if volatility < 0.35:
        return "variable"
    return "highly_variable"


def debt_to_income(total_emi: float, monthly_income: float) -> float:
    if monthly_income <= 0:
        return 0.0
    return round(total_emi / monthly_income, 3)


def disposable_income(monthly_income: float, expenses: float, emi: float) -> float:
    return round(monthly_income - expenses - emi, 2)


def investable_surplus(
    monthly_income: float, essential_expenses: float, emi: float
) -> float:
    return round(max(0.0, monthly_income - essential_expenses - emi), 2)


def emergency_fund_months(emergency_fund: float, monthly_expenses: float) -> float:
    if monthly_expenses <= 0:
        return 0.0
    return round(emergency_fund / monthly_expenses, 1)


def balance_risk(
    balance: float, upcoming_payments: float, expected_expenses: float
) -> Dict[str, object]:
    """Assess short-term liquidity risk. Returns level + shortfall."""
    required = upcoming_payments + expected_expenses
    shortfall = round(required - balance, 2)
    if balance <= 0 or required > balance:
        level = "high"
    elif required > 0.75 * balance:
        level = "moderate"
    else:
        level = "low"
    return {
        "level": level,
        "required": round(required, 2),
        "available": round(balance, 2),
        "shortfall": max(0.0, shortfall),
    }


def recommended_insurance_cover(
    annual_income: float, dependents: int, liabilities: float = 0.0
) -> float:
    """Simplified human-life-value heuristic (educational only).

    Base multiple of annual income scaled by dependents, plus outstanding
    liabilities. Not an actuarial calculation.
    """
    multiple = 10 if dependents and dependents > 0 else 7
    multiple += min(dependents or 0, 4)
    return round(annual_income * multiple + liabilities, 2)


def sip_future_value(monthly: float, annual_return_pct: float, years: int) -> float:
    """Future value of a monthly SIP (compound). Simulation only."""
    if monthly <= 0 or years <= 0:
        return 0.0
    r = (annual_return_pct / 12.0) / 100.0
    n = years * 12
    if r == 0:
        return round(monthly * n, 2)
    fv = monthly * (((1 + r) ** n - 1) / r) * (1 + r)
    return round(fv, 2)


# Illustrative annual-return assumptions by risk band (educational only, never a
# forecast). Shared by the investment agent's scenario projections.
SIP_RETURN_ASSUMPTIONS: Dict[str, float] = {"low": 6.0, "moderate": 9.0, "high": 12.0}


def sip_scenarios(
    monthly: float, years: int, return_assumptions: Dict[str, float] | None = None
) -> Dict[str, dict]:
    """Project a monthly SIP under several return assumptions (A/B/C scenarios).

    Returns an ordered mapping ``{scenario: {...}}``; each entry carries the
    assumed return, the projected value, the amount invested and the estimated
    gain. Pure simulation — the LLM must never produce these numbers.
    """
    assumptions = return_assumptions or SIP_RETURN_ASSUMPTIONS
    invested = round(monthly * years * 12, 2) if monthly > 0 and years > 0 else 0.0
    scenarios: Dict[str, dict] = {}
    for name, rate in assumptions.items():
        projected = sip_future_value(monthly, rate, years)
        scenarios[name] = {
            "assumed_annual_return_pct": rate,
            "projected_value": projected,
            "invested": invested,
            "estimated_gain": round(projected - invested, 2),
        }
    return scenarios


def required_monthly_sip(target_amount: float, annual_return_pct: float, years: int) -> float:
    """Monthly SIP needed to reach ``target_amount`` in ``years`` (inverse of FV).

    Deterministic goal-based helper — the LLM must never compute this.
    """
    if target_amount <= 0 or years <= 0:
        return 0.0
    r = (annual_return_pct / 12.0) / 100.0
    n = years * 12
    if r == 0:
        return round(target_amount / n, 2)
    factor = (((1 + r) ** n - 1) / r) * (1 + r)
    if factor == 0:
        return 0.0
    return round(target_amount / factor, 2)


def plan_goal(
    target_amount: float,
    years: int,
    annual_return_pct: float,
    current_monthly: float = 0.0,
) -> dict:
    """Deterministic goal-based plan: required SIP vs. the current contribution.

    Returns the monthly SIP required to hit ``target_amount`` in ``years`` at
    the assumed return, the corpus the current monthly contribution would reach,
    whether that keeps the goal on track, and the monthly shortfall if not.
    """
    required = required_monthly_sip(target_amount, annual_return_pct, years)
    projected = sip_future_value(current_monthly, annual_return_pct, years)
    return {
        "target_amount": round(float(target_amount), 2),
        "years": years,
        "assumed_annual_return_pct": annual_return_pct,
        "required_monthly_sip": required,
        "current_monthly": round(float(current_monthly), 2),
        "projected_with_current": projected,
        "on_track": projected >= target_amount,
        "monthly_shortfall": round(max(0.0, required - current_monthly), 2),
    }


def categorize_expenses(
    transactions: List[dict], amount_key: str = "amount", cat_key: str = "category"
) -> Dict[str, float]:
    """Sum debit amounts by category."""
    totals: Dict[str, float] = {}
    for t in transactions:
        if t.get("transaction_type") == "credit":
            continue
        cat = t.get(cat_key) or "other"
        totals[cat] = round(totals.get(cat, 0.0) + float(t.get(amount_key, 0.0)), 2)
    return dict(sorted(totals.items(), key=lambda kv: kv[1], reverse=True))


def expense_breakdown(category_totals: Dict[str, float], top_n: int = 5) -> Dict[str, object]:
    """Rank spending categories and compute each one's share of total spend.

    Deterministic spending-pattern summary — the LLM only narrates it, never
    computes it. ``category_totals`` is typically the output of
    :func:`categorize_expenses`.
    """
    total = round(sum(category_totals.values()), 2)
    ranked = sorted(category_totals.items(), key=lambda kv: kv[1], reverse=True)
    top = [
        {
            "category": cat,
            "amount": round(amt, 2),
            "share": round(amt / total, 3) if total else 0.0,
        }
        for cat, amt in ranked[:top_n]
    ]
    return {
        "total": total,
        "top_categories": top,
        "category_count": len(category_totals),
        "top_share": top[0]["share"] if top else 0.0,
    }


def amortize_with_extra(
    principal: float, annual_rate: float, tenure_months: int, extra_monthly: float = 0.0
) -> Dict[str, object]:
    """Amortize a loan month-by-month, optionally adding ``extra_monthly`` to each EMI.

    Returns the payoff tenure, total interest, total paid and monthly outflow.
    Purely deterministic simulation (educational) — the LLM must never compute
    a repayment schedule. ``feasible`` is ``False`` when the payment cannot even
    cover the monthly interest.
    """
    emi = calculate_emi(principal, annual_rate, tenure_months)
    result: Dict[str, object] = {
        "emi": emi,
        "monthly_payment": round(emi + max(0.0, extra_monthly), 2),
        "payoff_months": tenure_months,
        "total_interest": total_interest(principal, annual_rate, tenure_months),
        "total_payment": round(emi * tenure_months, 2),
        "feasible": True,
    }
    if principal <= 0 or tenure_months <= 0 or emi <= 0:
        return result
    if extra_monthly <= 0:
        return result  # base plan is the analytic amortization above

    r = (annual_rate / 12.0) / 100.0
    payment = emi + extra_monthly
    if r == 0:
        payoff = math.ceil(principal / payment)
        result.update(payoff_months=payoff, total_interest=0.0, total_payment=round(principal, 2))
        return result

    balance = principal
    interest_paid = 0.0
    paid_total = 0.0
    months = 0
    guard = tenure_months * 4 + 12  # generous upper bound; prepayment only shortens
    while balance > 1e-6 and months < guard:
        interest = balance * r
        principal_component = payment - interest
        if principal_component <= 0:
            result["feasible"] = False
            return result
        if principal_component >= balance:  # final, smaller payment clears the loan
            paid_total += balance + interest
            interest_paid += interest
            months += 1
            balance = 0.0
            break
        balance -= principal_component
        interest_paid += interest
        paid_total += payment
        months += 1
    result.update(
        payoff_months=months,
        total_interest=round(interest_paid, 2),
        total_payment=round(paid_total, 2),
    )
    return result


def alternative_repayments(
    principal: float,
    annual_rate: float,
    tenure_months: int,
    extra_monthly_options: Sequence[float] | None = None,
    rate_reduction_pct: float = 1.0,
) -> Dict[str, object]:
    """Compare the base repayment plan against deterministic what-if strategies.

    Scenarios: paying a fixed extra amount per month (defaults to 10% and 25%
    of the EMI) and refinancing to a lower rate. Each reports months and
    interest saved versus the base plan. Simulation only — not an offer of credit.
    """
    base = amortize_with_extra(principal, annual_rate, tenure_months, 0.0)
    emi = base["emi"]
    base_interest = base["total_interest"]

    if extra_monthly_options is None:
        extra_monthly_options = [round(emi * 0.10, 2), round(emi * 0.25, 2)]

    scenarios: List[Dict[str, object]] = []
    for extra in extra_monthly_options:
        if extra <= 0:
            continue
        sim = amortize_with_extra(principal, annual_rate, tenure_months, extra)
        scenarios.append(
            {
                "type": "extra_emi",
                "label": f"Pay ₹{extra:,.0f} extra per month",
                "extra_monthly": round(float(extra), 2),
                "monthly_payment": sim["monthly_payment"],
                "payoff_months": sim["payoff_months"],
                "months_saved": tenure_months - sim["payoff_months"],
                "total_interest": sim["total_interest"],
                "interest_saved": round(base_interest - sim["total_interest"], 2),
                "feasible": sim["feasible"],
            }
        )

    lower_rate = round(max(0.0, annual_rate - rate_reduction_pct), 2)
    refi = amortize_with_extra(principal, lower_rate, tenure_months, 0.0)
    scenarios.append(
        {
            "type": "rate_reduction",
            "label": f"Refinance {annual_rate:.1f}% → {lower_rate:.1f}%",
            "new_rate": lower_rate,
            "monthly_payment": refi["emi"],
            "payoff_months": refi["payoff_months"],
            "emi_reduction": round(emi - refi["emi"], 2),
            "total_interest": refi["total_interest"],
            "interest_saved": round(base_interest - refi["total_interest"], 2),
            "feasible": True,
        }
    )
    return {"base": base, "alternatives": scenarios}
