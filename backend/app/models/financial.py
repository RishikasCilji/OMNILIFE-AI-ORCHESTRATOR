"""Financial profile, transactions, loans, loan payments and reconciliation ledgers."""
from datetime import date
from typing import Optional

from sqlalchemy import Date, Float, ForeignKey, Integer, String, UniqueConstraint, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class FinancialProfile(Base, TimestampMixin):
    __tablename__ = "financial_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, unique=True)
    monthly_income_estimate: Mapped[float] = mapped_column(Float, default=0.0)
    monthly_expense_estimate: Mapped[float] = mapped_column(Float, default=0.0)
    emergency_fund: Mapped[float] = mapped_column(Float, default=0.0)
    # regular | irregular | seasonal
    income_frequency: Mapped[str] = mapped_column(String(32), default="regular")
    # Coefficient of variation of recent income (0 = stable)
    income_volatility: Mapped[float] = mapped_column(Float, default=0.0)
    current_balance: Mapped[float] = mapped_column(Float, default=0.0)


class Transaction(Base, TimestampMixin):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    transaction_date: Mapped[date] = mapped_column(Date)
    category: Mapped[str] = mapped_column(String(64), default="other")
    amount: Mapped[float] = mapped_column(Float)
    # credit | debit
    transaction_type: Mapped[str] = mapped_column(String(16))
    description: Mapped[Optional[str]] = mapped_column(String(255), default=None)
    # --- reconciliation provenance (soft references; see note in financial.py) ---
    # Normalized transaction/UTR/reference id used for duplicate detection.
    reference_id: Mapped[Optional[str]] = mapped_column(String(128), default=None, index=True)
    # Every other normalized payment identifier the source carried (UTR, bank ref…).
    alt_references: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    # Biller-side reference (bill number, or consumer no + billing period).
    biller_reference: Mapped[Optional[str]] = mapped_column(String(128), default=None, index=True)
    # Biller/merchant the payment went to.
    merchant: Mapped[Optional[str]] = mapped_column(String(128), default=None)
    # The document this transaction was imported from (soft ref to documents.id).
    source_document_id: Mapped[Optional[int]] = mapped_column(Integer, default=None, index=True)


class Loan(Base, TimestampMixin):
    __tablename__ = "loans"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    loan_type: Mapped[str] = mapped_column(String(64), default="personal")
    principal: Mapped[float] = mapped_column(Float)
    interest_rate: Mapped[float] = mapped_column(Float)  # annual %, e.g. 10.5
    tenure_months: Mapped[int] = mapped_column(Integer)
    emi: Mapped[float] = mapped_column(Float, default=0.0)
    start_date: Mapped[Optional[date]] = mapped_column(Date, default=None)
    status: Mapped[str] = mapped_column(String(32), default="active")
    # Last 4 characters of the lender's loan-account number (never the full number);
    # lets a repayment receipt be associated with this loan reliably.
    account_ref_last4: Mapped[Optional[str]] = mapped_column(String(8), default=None)
    # Principal still owed; reduced only by the principal component of verified payments.
    outstanding_principal: Mapped[Optional[float]] = mapped_column(Float, default=None)


class LoanPayment(Base, TimestampMixin):
    __tablename__ = "loan_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    loan_id: Mapped[int] = mapped_column(ForeignKey("loans.id"), index=True)
    due_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[float] = mapped_column(Float)
    paid: Mapped[bool] = mapped_column(default=False)
    paid_date: Mapped[Optional[date]] = mapped_column(Date, default=None)
    # What was actually paid against this instalment (partial payments leave paid=False).
    amount_paid: Mapped[Optional[float]] = mapped_column(Float, default=None)
    # Split of the payment — from the document when it states it, else from the
    # amortization schedule. Never "the whole EMI reduces principal".
    principal_component: Mapped[Optional[float]] = mapped_column(Float, default=None)
    interest_component: Mapped[Optional[float]] = mapped_column(Float, default=None)
    fees_component: Mapped[Optional[float]] = mapped_column(Float, default=None)
    # Reconciliation provenance (soft refs).
    reference_id: Mapped[Optional[str]] = mapped_column(String(128), default=None, index=True)
    source_document_id: Mapped[Optional[int]] = mapped_column(Integer, default=None, index=True)


class InsurancePayment(Base, TimestampMixin):
    """A premium payment recorded from a verified receipt (never from a notice)."""

    __tablename__ = "insurance_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    insurance_id: Mapped[Optional[int]] = mapped_column(Integer, default=None, index=True)
    amount: Mapped[float] = mapped_column(Float)
    paid_date: Mapped[Optional[date]] = mapped_column(Date, default=None)
    status: Mapped[str] = mapped_column(String(32), default="paid")
    reference_id: Mapped[Optional[str]] = mapped_column(String(128), default=None, index=True)
    source_document_id: Mapped[Optional[int]] = mapped_column(Integer, default=None, index=True)


class DocumentImport(Base, TimestampMixin):
    """Idempotency + reconciliation ledger for document-driven financial updates.

    One row records the outcome of importing a document into a module. A UNIQUE
    (document_id, target_module) constraint guarantees a document can be applied
    at most once per module — the backend enforces idempotency so a retried or
    repeated request can never apply the same transaction twice.
    """

    __tablename__ = "document_imports"
    __table_args__ = (
        UniqueConstraint("document_id", "target_module", name="uq_document_import_target"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    document_id: Mapped[int] = mapped_column(Integer, index=True)
    target_module: Mapped[str] = mapped_column(String(32))  # banking | lending | insurance | schemes
    # applied | duplicate | not_payable | needs_confirmation | failed | no_evidence
    status: Mapped[str] = mapped_column(String(32), default="pending")
    transaction_id: Mapped[Optional[int]] = mapped_column(Integer, default=None)
    reference_id: Mapped[Optional[str]] = mapped_column(String(128), default=None, index=True)
    amount: Mapped[Optional[float]] = mapped_column(Float, default=None)
    biller: Mapped[Optional[str]] = mapped_column(String(128), default=None)
    decision: Mapped[Optional[dict]] = mapped_column(JSON, default=None)
