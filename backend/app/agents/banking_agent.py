"""Banking agent — cashflow, income stability, and short-term liquidity risk.

Reads only synthetic banking data. Performs no transactions.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.agents.base import AgentResult, BaseAgent
from app.rules.engine import rule_engine
from app.tools import banking_tools, finance_tools


class BankingAgent(BaseAgent):
    name = "banking"
    domain = "banking"

    def analyze(self, db: Session, user_id: int, context: dict) -> AgentResult:
        summary = banking_tools.get_account_summary(db, user_id)
        cashflow = banking_tools.calculate_cashflow(db, user_id, months=6)
        income_series = banking_tools.monthly_income_series(db, user_id)
        upcoming = banking_tools.detect_upcoming_payments(db, user_id, days=30)
        transactions = banking_tools.get_recent_transactions(db, user_id, limit=300)
        tools_used = [
            "get_account_summary",
            "calculate_cashflow",
            "monthly_income_series",
            "detect_upcoming_payments",
            "get_recent_transactions",
            "categorize_expenses",
            "expense_breakdown",
        ]

        income_stats = finance_tools.income_statistics(income_series)
        volatility = income_stats["volatility"]
        stability = finance_tools.classify_income_stability(volatility)

        # Spending-pattern analysis (deterministic): categorize debits and rank them.
        spending_by_category = finance_tools.categorize_expenses(transactions)
        spending = finance_tools.expense_breakdown(spending_by_category)

        upcoming_total = round(sum(p["amount"] for p in upcoming), 2)
        risk = finance_tools.balance_risk(
            balance=summary["current_balance"],
            upcoming_payments=upcoming_total,
            expected_expenses=summary["monthly_expense_estimate"],
        )

        rule_ctx = {
            "monthly_income": summary["monthly_income_estimate"] or income_stats["mean"],
            "balance_risk_level": risk["level"],
        }
        triggered = rule_engine.evaluate(rule_ctx, domain=self.domain)

        findings = [
            f"Estimated monthly income is around ₹{rule_ctx['monthly_income']:,.0f} "
            f"with {stability.replace('_', ' ')} pattern (volatility {volatility}).",
            f"Over the last {cashflow['months']} months net cashflow was "
            f"₹{cashflow['net']:,.0f} (in ₹{cashflow['total_inflow']:,.0f} / "
            f"out ₹{cashflow['total_outflow']:,.0f}).",
        ]
        if spending["top_categories"]:
            top = spending["top_categories"][0]
            labels = ", ".join(
                f"{c['category']} (₹{c['amount']:,.0f})"
                for c in spending["top_categories"][:3]
            )
            findings.append(
                f"Top spending categories: {labels}. '{top['category']}' is "
                f"{top['share'] * 100:.0f}% of tracked spending."
            )
        if upcoming:
            findings.append(
                f"{len(upcoming)} upcoming payment(s) totalling ₹{upcoming_total:,.0f} "
                f"within 30 days; liquidity risk is {risk['level']}."
            )
        findings.extend(t["message"] for t in triggered)

        recommendations = [
            self._rec(
                title=t["message"],
                description=t["action"],
                reason=f"Triggered banking rule: {t['rule_id']}",
                action=t["action"],
                evidence={"balance_risk": risk, "cashflow_net": cashflow["net"]},
                severity=t["severity"],
                confidence=0.0,  # set below after scoring
                rec_type="alert" if t["severity"] == "alert" else "insight",
            )
            for t in triggered
        ]

        # Completeness: how many of the key banking inputs we actually have.
        present = sum(
            1
            for v in [
                summary["monthly_income_estimate"],
                summary["current_balance"],
                summary["monthly_expense_estimate"],
                income_series,
            ]
            if v
        )
        confidence, band, review = self._score(present, 4, triggered, sources=1)
        for r in recommendations:
            r["confidence"] = confidence
            r["requires_human_review"] = review

        return AgentResult(
            agent=self.name,
            status="completed" if present else "insufficient_data",
            confidence=confidence,
            confidence_band=band,
            requires_human_review=review,
            inputs_used=["financial_profile", "transactions", "loan_payments"],
            findings=findings,
            recommendations=recommendations,
            evidence={
                "account_summary": summary,
                "income_statistics": income_stats,
                "income_stability": stability,
                "cashflow": cashflow,
                "balance_risk": risk,
                "upcoming_payments": upcoming,
                "spending_by_category": spending_by_category,
                "spending_breakdown": spending,
            },
            tools_used=tools_used,
            narrative=self._narrate(findings, {"net_cashflow": cashflow["net"]}),
        )


banking_agent = BankingAgent()
