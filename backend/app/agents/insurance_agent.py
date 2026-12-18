"""Insurance agent — coverage-adequacy analysis (educational, indicative only)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import AgentResult, BaseAgent
from app.models.financial import Loan
from app.models.insurance import InsuranceProfile
from app.models.user import UserProfile
from app.rules.engine import rule_engine
from app.tools import banking_tools, finance_tools


class InsuranceAgent(BaseAgent):
    name = "insurance"
    domain = "insurance"

    def analyze(self, db: Session, user_id: int, context: dict) -> AgentResult:
        profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
        policies = list(
            db.execute(
                select(InsuranceProfile).where(InsuranceProfile.user_id == user_id)
            ).scalars().all()
        )
        summary = banking_tools.get_account_summary(db, user_id)
        liabilities = round(
            sum(
                loan.principal
                for loan in db.execute(
                    select(Loan).where(Loan.user_id == user_id, Loan.status == "active")
                ).scalars().all()
            ),
            2,
        )
        tools_used = ["recommended_insurance_cover", "get_account_summary"]

        annual_income = 0.0
        if profile and profile.annual_income:
            annual_income = float(profile.annual_income)
        elif summary["monthly_income_estimate"]:
            annual_income = summary["monthly_income_estimate"] * 12
        dependents = (profile.dependents if profile else 0) or 0

        recommended = finance_tools.recommended_insurance_cover(
            annual_income, dependents, liabilities
        )
        current_cover = round(sum(p.coverage_amount for p in policies), 2)

        rule_ctx = {"coverage_amount": current_cover, "recommended_cover": recommended}
        triggered = rule_engine.evaluate(rule_ctx, domain=self.domain)

        findings = [
            f"Existing recorded life/term coverage ≈ ₹{current_cover:,.0f} across "
            f"{len(policies)} policy(ies).",
            f"Indicative coverage estimate based on income, {dependents} dependent(s) "
            f"and ₹{liabilities:,.0f} liabilities ≈ ₹{recommended:,.0f} "
            f"(simplified human-life-value heuristic, not actuarial advice).",
        ]
        findings.extend(t["message"] for t in triggered)

        recommendations = [
            self._rec(
                title=t["message"],
                description=t["action"],
                reason=f"Triggered insurance rule: {t['rule_id']}",
                action=t["action"],
                evidence={"current_cover": current_cover, "recommended_cover": recommended},
                severity=t["severity"],
                rec_type="insight",
            )
            for t in triggered
        ]

        present = sum(1 for v in [annual_income, profile, policies or True] if v)
        confidence, band, review = self._score(present, 3, triggered, sources=1)
        for r in recommendations:
            r["confidence"] = confidence
            r["requires_human_review"] = review

        return AgentResult(
            agent=self.name,
            status="completed" if annual_income else "insufficient_data",
            confidence=confidence,
            confidence_band=band,
            requires_human_review=review,
            inputs_used=["user_profile", "insurance_profiles", "loans"],
            findings=findings,
            recommendations=recommendations,
            evidence={
                "current_cover": current_cover,
                "recommended_cover": recommended,
                "dependents": dependents,
                "liabilities": liabilities,
                "policies": [
                    {
                        "policy_type": p.policy_type,
                        "coverage_amount": p.coverage_amount,
                        "premium": p.premium,
                        "provider": p.provider,
                    }
                    for p in policies
                ],
                "disclaimer": "Indicative estimate only; not insurance advice or a solicitation.",
            },
            tools_used=tools_used,
            narrative=self._narrate(findings, {"recommended_cover": recommended}),
        )


insurance_agent = InsuranceAgent()
