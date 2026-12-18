"""Lending / EMI schemas."""
from __future__ import annotations

from datetime import date
from typing import List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class LoanIn(BaseModel):
    loan_type: str = "personal"
    principal: float = Field(gt=0)
    interest_rate: float = Field(ge=0, le=100)
    tenure_months: int = Field(gt=0, le=600)
    start_date: Optional[date] = None
    # Last 4 characters of the lender's loan-account number — lets a repayment
    # receipt be matched to this loan without storing the full number.
    account_ref_last4: Optional[str] = Field(default=None, max_length=8)


class LoanOut(ORMModel):
    id: int
    user_id: int
    loan_type: str
    principal: float
    interest_rate: float
    tenure_months: int
    emi: float
    start_date: Optional[date] = None
    status: str
    account_ref_last4: Optional[str] = None
    outstanding_principal: Optional[float] = None


class LoanPaymentOut(BaseModel):
    id: int
    due_date: date
    amount: float
    paid: bool
    paid_date: Optional[date] = None
    amount_paid: Optional[float] = None
    principal_component: Optional[float] = None
    interest_component: Optional[float] = None
    fees_component: Optional[float] = None
    # Masked for display; the raw reference stays on the server.
    reference_masked: Optional[str] = None
    source_document_id: Optional[int] = None
    # paid | partial | scheduled
    state: str = "scheduled"


class LoanPaymentsOut(BaseModel):
    loan_id: int
    payments: List[LoanPaymentOut] = []
    paid_count: int = 0
    partial_count: int = 0
    scheduled_count: int = 0
    total_paid: float = 0.0
    outstanding_principal: Optional[float] = None


class EMIRequest(BaseModel):
    principal: float = Field(gt=0)
    annual_rate: float = Field(ge=0, le=100)
    tenure_months: int = Field(gt=0, le=600)


class EMIResponse(BaseModel):
    emi: float
    total_payment: float
    total_interest: float
    tenure_months: int
