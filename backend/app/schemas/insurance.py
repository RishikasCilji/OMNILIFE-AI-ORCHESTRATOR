"""Insurance schemas."""
from __future__ import annotations

from datetime import date
from typing import List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class InsuranceProfileIn(BaseModel):
    policy_type: str = "term_life"
    coverage_amount: float = Field(default=0.0, ge=0)
    premium: float = Field(default=0.0, ge=0)
    provider: Optional[str] = None
    renewal_date: Optional[date] = None
    # Last 4 characters of the policy number — lets a premium receipt be matched
    # to this policy without storing the full number.
    policy_ref_last4: Optional[str] = Field(default=None, max_length=8)


class InsuranceProfileOut(ORMModel):
    id: int
    user_id: int
    policy_type: str
    coverage_amount: float
    premium: float
    provider: Optional[str] = None
    renewal_date: Optional[date] = None
    policy_ref_last4: Optional[str] = None
    last_premium_paid_date: Optional[date] = None


class InsurancePaymentOut(BaseModel):
    id: int
    insurance_id: Optional[int] = None
    amount: float
    paid_date: Optional[date] = None
    status: str
    # Masked for display; the raw reference stays on the server.
    reference_masked: Optional[str] = None
    source_document_id: Optional[int] = None


class InsurancePaymentsOut(BaseModel):
    policy_id: Optional[int] = None
    payments: List[InsurancePaymentOut] = []
    total_paid: float = 0.0
    last_paid_date: Optional[date] = None
