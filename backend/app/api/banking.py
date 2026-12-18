"""Banking router: synthetic account summary, transactions, cashflow, analysis."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.banking_agent import banking_agent
from app.api.deps import require_consent
from app.database import get_db
from app.models.financial import Transaction
from app.models.user import User
from app.schemas.banking import AccountSummaryOut, CashflowOut, TransactionOut
from app.security.auth import get_current_user
from app.tools import banking_tools

router = APIRouter(prefix="/banking", tags=["banking"])


@router.get("/summary", response_model=AccountSummaryOut)
def summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return AccountSummaryOut(**banking_tools.get_account_summary(db, user.id))


@router.get("/transactions", response_model=List[TransactionOut])
def transactions(
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(Transaction)
        .where(Transaction.user_id == user.id)
        .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
        .limit(limit)
    ).scalars().all()
    # References are masked for display; the raw value never leaves the server.
    return [TransactionOut.from_orm_row(row) for row in rows]


@router.get("/cashflow", response_model=CashflowOut)
def cashflow(
    months: int = Query(6, ge=1, le=24),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return banking_tools.calculate_cashflow(db, user.id, months=months)


@router.get("/analyze")
def analyze(
    user: User = Depends(require_consent("financial_analysis")),
    db: Session = Depends(get_db),
) -> dict:
    """Run the banking agent and return its standardised result."""
    return banking_agent.run(db, user.id).to_dict()
