"""Dashboard router: a single lightweight snapshot for the home screen.

Aggregates cheap DB reads only (no agent runs), so the dashboard loads fast.
Deep analysis lives behind the per-domain ``/analyze`` and ``/orchestrate``
endpoints.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_or_create_financial, get_or_create_portfolio
from app.database import get_db
from app.models.audit import Notification
from app.models.financial import Loan
from app.models.insurance import InsuranceProfile
from app.models.investment import Holding
from app.models.recommendation import Recommendation
from app.models.user import User
from app.schemas.common import DISCLAIMER
from app.security.auth import get_current_user
from app.services import market_data
from app.tools import banking_tools, finance_tools

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    fp = get_or_create_financial(db, user.id)
    summary = banking_tools.get_account_summary(db, user.id)
    cashflow = banking_tools.calculate_cashflow(db, user.id, months=6)

    # Lending snapshot
    active_loans = list(
        db.execute(
            select(Loan).where(Loan.user_id == user.id, Loan.status == "active")
        ).scalars().all()
    )
    total_emi = banking_tools.total_monthly_emi(db, user.id)
    monthly_income = summary["monthly_income_estimate"] or 0.0
    dti = finance_tools.debt_to_income(total_emi, monthly_income)

    # Investment snapshot
    pf = get_or_create_portfolio(db, user.id)
    holdings = db.execute(
        select(Holding).where(Holding.portfolio_id == pf.id)
    ).scalars().all()
    holdings_value = 0.0
    for h in holdings:
        if h.quantity > 0 and market_data.is_valid_symbol(h.symbol):
            holdings_value += market_data.get_quote(h.symbol) * h.quantity
    portfolio_value = round(pf.cash_balance + holdings_value, 2)

    # Insurance snapshot
    policies = list(
        db.execute(
            select(InsuranceProfile).where(InsuranceProfile.user_id == user.id)
        ).scalars().all()
    )
    total_cover = round(sum(p.coverage_amount for p in policies), 2)

    # Recommendations / notifications counts
    active_recs = db.scalar(
        select(func.count()).select_from(Recommendation).where(
            Recommendation.user_id == user.id, Recommendation.status == "active"
        )
    ) or 0
    review_recs = db.scalar(
        select(func.count()).select_from(Recommendation).where(
            Recommendation.user_id == user.id,
            Recommendation.status == "active",
            Recommendation.requires_human_review.is_(True),
        )
    ) or 0
    unread_notifs = db.scalar(
        select(func.count()).select_from(Notification).where(
            Notification.user_id == user.id,
            Notification.read.is_(False),
            Notification.dismissed.is_(False),
        )
    ) or 0

    return {
        "user": {"id": user.id, "name": user.full_name, "role": user.role},
        "banking": {
            "current_balance": summary["current_balance"],
            "monthly_income_estimate": summary["monthly_income_estimate"],
            "monthly_expense_estimate": summary["monthly_expense_estimate"],
            "emergency_fund": summary["emergency_fund"],
            "emergency_fund_months": finance_tools.emergency_fund_months(
                summary["emergency_fund"], summary["monthly_expense_estimate"]
            ),
            "net_cashflow_6m": cashflow["net"],
        },
        "lending": {
            "active_loans": len(active_loans),
            "total_monthly_emi": total_emi,
            "debt_to_income": dti,
        },
        "investment": {
            "portfolio_value": portfolio_value,
            "cash_balance": round(pf.cash_balance, 2),
            "holdings_count": sum(1 for h in holdings if h.quantity > 0),
            "total_pnl": round(portfolio_value - pf.starting_cash, 2),
        },
        "insurance": {
            "policies": len(policies),
            "total_coverage": total_cover,
        },
        "recommendations": {
            "active": int(active_recs),
            "pending_review": int(review_recs),
        },
        "notifications": {"unread": int(unread_notifs)},
        "cashflow_series": cashflow["series"],
        "disclaimer": DISCLAIMER,
    }
