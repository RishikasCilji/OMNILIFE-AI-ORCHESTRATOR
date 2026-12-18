"""Investment agent — surplus, emergency-fund adequacy, and educational SIP illustration.

All projections are clearly simulated and labelled as educational, never a
promise of returns.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import AgentResult, BaseAgent
from app.models.investment import InvestmentProfile
from app.rules.engine import rule_engine
from app.tools import banking_tools, finance_tools

# Illustrative (educational) annual return assumptions by risk preference.
_RETURN_ASSUMPTION = {"low": 6.0, "moderate": 9.0, "high": 12.0}


def _normalize_goals(goals) -> list[dict]:
    """Coerce a stored ``goals`` value into a clean list of goal specs.

    Accepts either a raw list of goal dicts or a dict wrapping them under an
    ``items``/``goals`` key. Silently drops malformed entries — a goal needs a
    positive target amount and a positive horizon in years to be planned.
    """
    if not goals:
        return []
    raw = goals
    if isinstance(goals, dict):
        raw = goals.get("items") or goals.get("goals") or []
    if not isinstance(raw, list):
        return []
    cleaned: list[dict] = []
    for g in raw:
        if not isinstance(g, dict):
            continue
        try:
            target = float(g.get("target_amount") or 0)
            years = int(g.get("years") or 0)
        except (TypeError, ValueError):
            continue
        if target <= 0 or years <= 0:
            continue
        cleaned.append(
            {"name": str(g.get("name") or "Goal"), "target_amount": target, "years": years}
        )
    return cleaned


class InvestmentAgent(BaseAgent):
    name = "investment"
    domain = "investment"

    def analyze(self, db: Session, user_id: int, context: dict) -> AgentResult:
        summary = banking_tools.get_account_summary(db, user_id)
        total_emi = banking_tools.total_monthly_emi(db, user_id)
        profile = db.scalar(
            select(InvestmentProfile).where(InvestmentProfile.user_id == user_id)
        )
        tools_used = [
            "get_account_summary", "total_monthly_emi", "sip_future_value", "sip_scenarios",
        ]

        income = summary["monthly_income_estimate"]
        expenses = summary["monthly_expense_estimate"]
        surplus = finance_tools.investable_surplus(income, expenses, total_emi)
        ef_months = finance_tools.emergency_fund_months(summary["emergency_fund"], expenses)

        risk = (profile.risk_preference if profile else "moderate") or "moderate"
        horizon = (profile.investment_horizon_years if profile else 5) or 5
        monthly_capacity = (profile.monthly_capacity if profile else surplus) or surplus
        assumed_return = _RETURN_ASSUMPTION.get(risk, 9.0)
        projected = finance_tools.sip_future_value(monthly_capacity, assumed_return, horizon)
        # A/B/C conservative / moderate / optimistic projections (a range, not a forecast).
        scenarios = finance_tools.sip_scenarios(monthly_capacity, horizon)

        # Goal-based planning: required SIP vs. the current monthly capacity.
        goals = _normalize_goals(profile.goals if profile else None)
        goal_plans: list[dict] = []
        for g in goals:
            plan = finance_tools.plan_goal(
                g["target_amount"], g["years"], assumed_return, monthly_capacity
            )
            plan["name"] = g["name"]
            goal_plans.append(plan)
        if goal_plans:
            tools_used.append("plan_goal")

        rule_ctx = {"emergency_fund_months": ef_months, "investable_surplus": surplus}
        triggered = rule_engine.evaluate(rule_ctx, domain=self.domain)

        findings = [
            f"Estimated investable surplus after expenses and EMIs ≈ ₹{surplus:,.0f}/month.",
            f"Emergency reserve covers about {ef_months} month(s) of expenses.",
            f"Educational illustration: investing ₹{monthly_capacity:,.0f}/month for "
            f"{horizon} year(s) could grow to about "
            f"₹{scenarios['low']['projected_value']:,.0f} (conservative, {scenarios['low']['assumed_annual_return_pct']:.0f}%), "
            f"₹{scenarios['moderate']['projected_value']:,.0f} (moderate, {scenarios['moderate']['assumed_annual_return_pct']:.0f}%) or "
            f"₹{scenarios['high']['projected_value']:,.0f} (optimistic, {scenarios['high']['assumed_annual_return_pct']:.0f}%) — "
            f"a range of simulations, not a prediction.",
        ]
        for plan in goal_plans:
            if plan["on_track"]:
                findings.append(
                    f"Goal '{plan['name']}': ₹{plan['current_monthly']:,.0f}/month is on track to reach "
                    f"₹{plan['target_amount']:,.0f} in {plan['years']} year(s) at an assumed "
                    f"{assumed_return:.0f}%."
                )
            else:
                findings.append(
                    f"Goal '{plan['name']}': reaching ₹{plan['target_amount']:,.0f} in {plan['years']} "
                    f"year(s) needs ≈ ₹{plan['required_monthly_sip']:,.0f}/month "
                    f"(₹{plan['monthly_shortfall']:,.0f} more than the current "
                    f"₹{plan['current_monthly']:,.0f})."
                )
        findings.extend(t["message"] for t in triggered)

        recommendations = [
            self._rec(
                title=t["message"],
                description=t["action"],
                reason=f"Triggered investment rule: {t['rule_id']}",
                action=t["action"],
                evidence={"emergency_fund_months": ef_months, "investable_surplus": surplus},
                severity=t["severity"],
                rec_type="insight",
            )
            for t in triggered
        ]
        for plan in goal_plans:
            if plan["on_track"]:
                continue
            recommendations.append(
                self._rec(
                    title=f"Step up your SIP for goal '{plan['name']}'",
                    description=(
                        f"Increase monthly investing by about ₹{plan['monthly_shortfall']:,.0f} "
                        f"to stay on track for ₹{plan['target_amount']:,.0f} in {plan['years']} year(s)."
                    ),
                    reason=(
                        f"At the assumed {assumed_return:.0f}% return, the current "
                        f"₹{plan['current_monthly']:,.0f}/month projects to "
                        f"₹{plan['projected_with_current']:,.0f} — short of the target."
                    ),
                    action=f"Consider a monthly SIP of ≈ ₹{plan['required_monthly_sip']:,.0f}.",
                    evidence=plan,
                    severity="info",
                    rec_type="insight",
                )
            )

        present = sum(1 for v in [income, expenses, summary["emergency_fund"], profile] if v)
        confidence, band, review = self._score(present, 4, triggered, sources=1)
        for r in recommendations:
            r["confidence"] = confidence
            r["requires_human_review"] = review

        return AgentResult(
            agent=self.name,
            status="completed" if income else "insufficient_data",
            confidence=confidence,
            confidence_band=band,
            requires_human_review=review,
            inputs_used=["financial_profile", "investment_profile", "loans"],
            findings=findings,
            recommendations=recommendations,
            evidence={
                "investable_surplus": surplus,
                "emergency_fund_months": ef_months,
                "risk_preference": risk,
                "horizon_years": horizon,
                "assumed_annual_return_pct": assumed_return,
                "projected_value": projected,
                "scenarios": scenarios,
                "goal_plans": goal_plans,
                "disclaimer": "Projections are illustrative simulations, not guaranteed returns.",
            },
            tools_used=tools_used,
            narrative=self._narrate(findings, {"investable_surplus": surplus}),
        )


investment_agent = InvestmentAgent()
