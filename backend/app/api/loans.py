"""Loans / EMI router: list & create loans, EMI calculator, lending analysis."""
from __future__ import annotations

import re
from datetime import date
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.lending_agent import lending_agent
from app.api.deps import require_consent
from app.database import get_db
from app.models.financial import Loan, LoanPayment
from app.models.user import User
from app.schemas.common import DISCLAIMER
from app.schemas.lending import (
    EMIRequest,
    EMIResponse,
    LoanIn,
    LoanOut,
    LoanPaymentsOut,
    LoanPaymentOut,
)
from app.security.auth import get_current_user
from app.security.masking import mask_last_four
from app.services import audit_service
from app.tools import finance_tools

router = APIRouter(prefix="/loans", tags=["loans"])


def _add_months(d: date, months: int) -> date:
    """Add ``months`` to a date without requiring python-dateutil."""
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    day = min(d.day, 28)  # avoid end-of-month overflow
    return date(year, month, day)


@router.get("", response_model=List[LoanOut])
def list_loans(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return list(db.execute(select(Loan).where(Loan.user_id == user.id)).scalars().all())


@router.post("", response_model=LoanOut, status_code=201)
def create_loan(
    payload: LoanIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    emi = finance_tools.calculate_emi(
        payload.principal, payload.interest_rate, payload.tenure_months
    )
    start = payload.start_date or date.today()
    ref = re.sub(r"[^A-Za-z0-9]", "", payload.account_ref_last4 or "").upper()
    loan = Loan(
        user_id=user.id,
        loan_type=payload.loan_type,
        principal=payload.principal,
        interest_rate=payload.interest_rate,
        tenure_months=payload.tenure_months,
        emi=emi,
        start_date=start,
        status="active",
        account_ref_last4=ref[-4:] or None,
        outstanding_principal=payload.principal,
    )
    db.add(loan)
    db.flush()

    # Generate a simple monthly repayment schedule (capped for demo sanity).
    for i in range(1, min(payload.tenure_months, 120) + 1):
        db.add(
            LoanPayment(loan_id=loan.id, due_date=_add_months(start, i), amount=emi, paid=False)
        )
    db.commit()
    db.refresh(loan)
    audit_service.log_action(db, user_id=user.id, action="loan.create", detail={"emi": emi})
    db.commit()
    return loan


@router.get("/{loan_id}/payments", response_model=LoanPaymentsOut)
def loan_payments(
    loan_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Repayment history: what each instalment's payment was and how it split.

    Components come from the document when it states them, otherwise from the
    loan's amortization schedule — the whole EMI is never booked as principal.
    """
    loan = db.scalar(select(Loan).where(Loan.id == loan_id, Loan.user_id == user.id))
    if loan is None:
        raise HTTPException(404, "Loan not found.")
    rows = list(db.execute(
        select(LoanPayment).where(LoanPayment.loan_id == loan.id).order_by(LoanPayment.due_date)
    ).scalars().all())
    payments = [
        LoanPaymentOut(
            id=p.id, due_date=p.due_date, amount=p.amount, paid=p.paid, paid_date=p.paid_date,
            amount_paid=p.amount_paid, principal_component=p.principal_component,
            interest_component=p.interest_component, fees_component=p.fees_component,
            reference_masked=mask_last_four(p.reference_id) if p.reference_id else None,
            source_document_id=p.source_document_id,
            state="paid" if p.paid else ("partial" if p.amount_paid else "scheduled"),
        )
        for p in rows
    ]
    return LoanPaymentsOut(
        loan_id=loan.id, payments=payments,
        paid_count=sum(1 for p in rows if p.paid),
        partial_count=sum(1 for p in rows if not p.paid and p.amount_paid),
        scheduled_count=sum(1 for p in rows if not p.paid and not p.amount_paid),
        total_paid=round(sum(p.amount_paid or 0.0 for p in rows), 2),
        outstanding_principal=loan.outstanding_principal,
    )


@router.post("/emi-calculator", response_model=EMIResponse)
def emi_calculator(payload: EMIRequest, _: User = Depends(get_current_user)) -> EMIResponse:
    summary = finance_tools.amortization_summary(
        payload.principal, payload.annual_rate, payload.tenure_months
    )
    return EMIResponse(**summary)


@router.get("/analyze")
def analyze(
    user: User = Depends(require_consent("financial_analysis")),
    db: Session = Depends(get_db),
) -> dict:
    return lending_agent.run(db, user.id).to_dict()


@router.get("/{loan_id}/analysis")
def loan_analysis(
    loan_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Per-loan repayment analysis: amortization + deterministic what-if options.

    All figures come from :mod:`app.tools.finance_tools` (never the LLM). The
    alternatives — paying extra each month, or refinancing to a lower rate — are
    simulations for education, not offers of credit.
    """
    loan = db.scalar(select(Loan).where(Loan.id == loan_id, Loan.user_id == user.id))
    if loan is None:
        raise HTTPException(404, "Loan not found.")

    amortization = finance_tools.amortization_summary(
        loan.principal, loan.interest_rate, loan.tenure_months
    )
    repayment_options = finance_tools.alternative_repayments(
        loan.principal, loan.interest_rate, loan.tenure_months
    )
    payments = list(
        db.execute(select(LoanPayment).where(LoanPayment.loan_id == loan.id)).scalars().all()
    )
    paid = sum(1 for p in payments if p.paid)
    return {
        "loan": {
            "id": loan.id,
            "loan_type": loan.loan_type,
            "principal": loan.principal,
            "interest_rate": loan.interest_rate,
            "tenure_months": loan.tenure_months,
            "emi": loan.emi,
            "status": loan.status,
        },
        "amortization": amortization,
        "repayment_options": repayment_options,
        "schedule": {
            "total_installments": len(payments),
            "paid": paid,
            "remaining": len(payments) - paid,
        },
        "disclaimer": DISCLAIMER,
    }
