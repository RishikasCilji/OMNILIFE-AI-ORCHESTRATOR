"""Lending / EMI agent — debt burden and repayment-risk analysis.

Explains EMI burden using deterministic math; never approves or offers credit.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import AgentResult, BaseAgent
from app.models.financial import Loan
from app.rules.engine import rule_engine
from app.tools import banking_tools, finance_tools


def _pct(ratio: float) -> str:
    """Format a 0-1 ratio as a whole-number percentage string."""
    return f"{round(ratio * 100)}%"


class LendingAgent(BaseAgent):
    name = "lending"
    domain = "lending"

    def analyze(self, db: Session, user_id: int, context: dict) -> AgentResult:
        summary = banking_tools.get_account_summary(db, user_id)
        total_emi = banking_tools.total_monthly_emi(db, user_id)
        income_series = banking_tools.monthly_income_series(db, user_id)
        loans = list(
            db.execute(
                select(Loan).where(Loan.user_id == user_id, Loan.status == "active")
            ).scalars().all()
        )
        tools_used = ["get_account_summary", "total_monthly_emi", "monthly_income_series"]

        monthly_income = summary["monthly_income_estimate"] or finance_tools.income_statistics(
            income_series
        )["mean"]
        dti = finance_tools.debt_to_income(total_emi, monthly_income)
        volatility = finance_tools.income_statistics(income_series)["volatility"]
        disposable = finance_tools.disposable_income(
            monthly_income, summary["monthly_expense_estimate"], total_emi
        )

        rule_ctx = {"dti": dti, "income_volatility": volatility}
        triggered = rule_engine.evaluate(rule_ctx, domain=self.domain)

        findings = [
            f"Active loans: {len(loans)}. Total monthly EMI ≈ ₹{total_emi:,.0f}.",
            f"EMI-to-income ratio (DTI) is {_pct(dti)} of estimated income.",
            f"Estimated disposable income after expenses and EMIs ≈ ₹{disposable:,.0f}.",
        ]
        findings.extend(t["message"] for t in triggered)

        recommendations = [
            self._rec(
                title=t["message"],
                description=t["action"],
                reason=f"Triggered lending rule: {t['rule_id']} (DTI={dti})",
                action=t["action"],
                evidence={"dti": dti, "total_emi": total_emi, "income": monthly_income},
                severity=t["severity"],
                rec_type="alert" if t["severity"] == "alert" else "insight",
            )
            for t in triggered
        ]

        present = sum(1 for v in [monthly_income, total_emi or loans, income_series] if v)
        confidence, band, review = self._score(present, 3, triggered, sources=1)
        for r in recommendations:
            r["confidence"] = confidence
            r["requires_human_review"] = review

        return AgentResult(
            agent=self.name,
            status="completed" if monthly_income else "insufficient_data",
            confidence=confidence,
            confidence_band=band,
            requires_human_review=review,
            inputs_used=["financial_profile", "loans", "transactions"],
            findings=findings,
            recommendations=recommendations,
            evidence={
                "dti": dti,
                "total_monthly_emi": total_emi,
                "disposable_income": disposable,
                "income_volatility": volatility,
                "active_loans": [
                    {
                        "loan_type": loan.loan_type,
                        "principal": loan.principal,
                        "emi": loan.emi,
                        "interest_rate": loan.interest_rate,
                        "tenure_months": loan.tenure_months,
                    }
                    for loan in loans
                ],
            },
            tools_used=tools_used,
            narrative=self._narrate(findings, {"dti": dti, "disposable_income": disposable}),
        )


lending_agent = LendingAgent()
