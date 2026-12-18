"""Banking schemas."""
from __future__ import annotations

from datetime import date
from typing import List, Optional

from pydantic import BaseModel

from app.schemas.common import ORMModel


class AccountSummaryOut(BaseModel):
    current_balance: float
    monthly_income_estimate: float
    monthly_expense_estimate: float
    emergency_fund: float
    income_frequency: str
    income_volatility: float


class TransactionOut(ORMModel):
    id: int
    transaction_date: date
    category: str
    amount: float
    transaction_type: str
    description: Optional[str] = None
    merchant: Optional[str] = None
    # Full references are never returned — only the masked tail, for traceability.
    reference_masked: Optional[str] = None
    source_document_id: Optional[int] = None

    @classmethod
    def from_orm_row(cls, row) -> "TransactionOut":
        from app.security.masking import mask_last_four

        return cls(
            id=row.id, transaction_date=row.transaction_date, category=row.category,
            amount=row.amount, transaction_type=row.transaction_type, description=row.description,
            merchant=row.merchant,
            reference_masked=mask_last_four(row.reference_id) if row.reference_id else None,
            source_document_id=row.source_document_id,
        )


class CashflowItem(BaseModel):
    month: str
    inflow: float
    outflow: float
    net: float


class CashflowOut(BaseModel):
    series: List[CashflowItem]
    total_inflow: float
    total_outflow: float
    net: float
    months: int
