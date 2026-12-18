"""DB-reading banking helpers (mock/simulated banking data — never real).

These read synthetic transactions/loans from the database and shape them for
the agents. They perform NO transactions.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.financial import FinancialProfile, Loan, LoanPayment, Transaction


def get_account_summary(db: Session, user_id: int) -> Dict[str, float]:
    fp = db.scalar(select(FinancialProfile).where(FinancialProfile.user_id == user_id))
    if not fp:
        return {
            "current_balance": 0.0,
            "monthly_income_estimate": 0.0,
            "monthly_expense_estimate": 0.0,
            "emergency_fund": 0.0,
            "income_frequency": "unknown",
            "income_volatility": 0.0,
        }
    return {
        "current_balance": fp.current_balance,
        "monthly_income_estimate": fp.monthly_income_estimate,
        "monthly_expense_estimate": fp.monthly_expense_estimate,
        "emergency_fund": fp.emergency_fund,
        "income_frequency": fp.income_frequency,
        "income_volatility": fp.income_volatility,
    }


def get_recent_transactions(db: Session, user_id: int, limit: int = 50) -> List[dict]:
    rows = db.scalars(
        select(Transaction)
        .where(Transaction.user_id == user_id)
        .order_by(Transaction.transaction_date.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": t.id,
            "date": t.transaction_date.isoformat(),
            "category": t.category,
            "amount": t.amount,
            "transaction_type": t.transaction_type,
            "description": t.description,
        }
        for t in rows
    ]


def monthly_income_series(db: Session, user_id: int) -> List[float]:
    """Sum credit transactions per calendar month -> ordered list (oldest first)."""
    rows = db.scalars(
        select(Transaction).where(
            Transaction.user_id == user_id, Transaction.transaction_type == "credit"
        )
    ).all()
    buckets: Dict[str, float] = defaultdict(float)
    for t in rows:
        key = t.transaction_date.strftime("%Y-%m")
        buckets[key] += t.amount
    return [buckets[k] for k in sorted(buckets.keys())]


def calculate_cashflow(db: Session, user_id: int, months: int = 6) -> Dict[str, object]:
    rows = db.scalars(
        select(Transaction).where(Transaction.user_id == user_id)
    ).all()
    inflow_by_month: Dict[str, float] = defaultdict(float)
    outflow_by_month: Dict[str, float] = defaultdict(float)
    for t in rows:
        key = t.transaction_date.strftime("%Y-%m")
        if t.transaction_type == "credit":
            inflow_by_month[key] += t.amount
        else:
            outflow_by_month[key] += t.amount

    keys = sorted(set(inflow_by_month) | set(outflow_by_month))[-months:]
    series = [
        {
            "month": k,
            "inflow": round(inflow_by_month.get(k, 0.0), 2),
            "outflow": round(outflow_by_month.get(k, 0.0), 2),
            "net": round(inflow_by_month.get(k, 0.0) - outflow_by_month.get(k, 0.0), 2),
        }
        for k in keys
    ]
    total_in = round(sum(s["inflow"] for s in series), 2)
    total_out = round(sum(s["outflow"] for s in series), 2)
    return {
        "series": series,
        "total_inflow": total_in,
        "total_outflow": total_out,
        "net": round(total_in - total_out, 2),
        "months": len(series),
    }


def detect_upcoming_payments(db: Session, user_id: int, days: int = 30) -> List[dict]:
    """Upcoming (unpaid) loan payments within ``days`` from today."""
    horizon = date.today() + timedelta(days=days)
    loan_ids = db.scalars(select(Loan.id).where(Loan.user_id == user_id)).all()
    if not loan_ids:
        return []
    rows = db.scalars(
        select(LoanPayment).where(
            LoanPayment.loan_id.in_(loan_ids),
            LoanPayment.paid == False,  # noqa: E712
            LoanPayment.due_date <= horizon,
        ).order_by(LoanPayment.due_date)
    ).all()
    return [
        {"loan_id": p.loan_id, "due_date": p.due_date.isoformat(), "amount": p.amount}
        for p in rows
    ]


def total_monthly_emi(db: Session, user_id: int) -> float:
    loans = db.scalars(
        select(Loan).where(Loan.user_id == user_id, Loan.status == "active")
    ).all()
    return round(sum(loan.emi for loan in loans), 2)
