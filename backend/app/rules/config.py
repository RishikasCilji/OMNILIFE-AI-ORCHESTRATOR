"""Configurable rule definitions.

Rules are DATA, not prompt text. Each rule has an id, domain, severity, a
pure ``condition`` over a context dict, and a ``message`` template. Thresholds
live in ``THRESHOLDS`` so they can be tuned without touching logic.
"""
from __future__ import annotations

from typing import Callable, Dict, List, TypedDict

THRESHOLDS = {
    "emi_burden_ratio": 0.40,       # EMI / income above this => burden
    "emi_burden_high_ratio": 0.55,
    "income_risk_floor": 15000.0,   # monthly income below this => income risk
    "emergency_fund_months": 3.0,   # months of expenses recommended
    "high_volatility": 0.35,        # income coefficient of variation
    "low_balance_ratio": 1.0,       # balance < upcoming obligations
    "coverage_gap_ratio": 0.6,      # coverage < 60% of requirement => gap
    "surplus_investable_floor": 2000.0,
}


class Rule(TypedDict):
    id: str
    domain: str
    severity: str
    weight: float
    condition: Callable[[Dict], bool]
    message: str
    action: str


def _pct(value: float) -> str:
    return f"{round(value * 100)}%"


RULES: List[Rule] = [
    {
        "id": "income_risk_low",
        "domain": "banking",
        "severity": "warning",
        "weight": 1.0,
        "condition": lambda c: 0 < c.get("monthly_income", 0)
        < THRESHOLDS["income_risk_floor"],
        "message": "Estimated monthly income is low relative to typical essential costs.",
        "action": "Review essential expenses and consider a small liquidity buffer.",
    },
    {
        "id": "income_high_volatility",
        "domain": "lending",
        "severity": "warning",
        "weight": 1.0,
        "condition": lambda c: c.get("income_volatility", 0)
        >= THRESHOLDS["high_volatility"],
        "message": "Income appears highly variable, so fixed monthly commitments carry more risk in low-income months.",
        "action": "Prefer flexible repayment and maintain a larger reserve.",
    },
    {
        "id": "emi_burden_high",
        "domain": "lending",
        "severity": "alert",
        "weight": 1.0,
        "condition": lambda c: c.get("dti", 0) >= THRESHOLDS["emi_burden_high_ratio"],
        "message": "EMI obligations consume a large share of estimated income.",
        "action": "Consider repayment restructuring options in the simulator.",
    },
    {
        "id": "emi_burden_moderate",
        "domain": "lending",
        "severity": "warning",
        "weight": 0.8,
        "condition": lambda c: THRESHOLDS["emi_burden_ratio"]
        <= c.get("dti", 0)
        < THRESHOLDS["emi_burden_high_ratio"],
        "message": "EMI-to-income ratio is above the commonly suggested comfort level.",
        "action": "Monitor the EMI burden and avoid taking on new obligations.",
    },
    {
        "id": "low_balance_risk",
        "domain": "banking",
        "severity": "alert",
        "weight": 1.0,
        "condition": lambda c: c.get("balance_risk_level") == "high",
        "message": "Available balance may be insufficient to comfortably cover upcoming obligations.",
        "action": "Prioritize the upcoming payment and defer non-essential spending.",
    },
    {
        "id": "emergency_fund_low",
        "domain": "investment",
        "severity": "warning",
        "weight": 0.9,
        "condition": lambda c: c.get("emergency_fund_months", 99)
        < THRESHOLDS["emergency_fund_months"],
        "message": "Emergency reserve appears below the commonly suggested 3 months of expenses.",
        "action": "Consider building the emergency reserve before increasing investments.",
    },
    {
        "id": "investable_surplus_available",
        "domain": "investment",
        "severity": "info",
        "weight": 0.7,
        "condition": lambda c: c.get("investable_surplus", 0)
        >= THRESHOLDS["surplus_investable_floor"],
        "message": "There appears to be an investable surplus after essential expenses and EMIs.",
        "action": "Explore the educational investment scenarios.",
    },
    {
        "id": "insurance_coverage_gap",
        "domain": "insurance",
        "severity": "warning",
        "weight": 1.0,
        "condition": lambda c: c.get("coverage_amount", 0)
        < THRESHOLDS["coverage_gap_ratio"] * c.get("recommended_cover", 0)
        and c.get("recommended_cover", 0) > 0,
        "message": "Current recorded coverage may not fully cover the estimated household financial dependency.",
        "action": "Review coverage against estimated requirement (indicative only).",
    },
    {
        "id": "missing_document",
        "domain": "kyc",
        "severity": "info",
        "weight": 0.6,
        "condition": lambda c: bool(c.get("missing_documents")),
        "message": "Some documents required for certain schemes appear to be missing.",
        "action": "Prepare the listed documents before applying.",
    },
]


def get_thresholds() -> Dict[str, float]:
    return dict(THRESHOLDS)
