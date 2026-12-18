"""Privacy service: right-to-erasure (data deletion) support.

Implements the spec's "right to be forgotten" (section 13). ``erase_user``
removes every row belonging to a user in foreign-key-safe order — children
before parents — so it works even on databases that enforce FK constraints
(PostgreSQL in Docker), where the models declare no ON DELETE CASCADE.
"""
from __future__ import annotations

from typing import Dict

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.audit import AgentRun, AuditLog, Notification
from app.models.consent import Consent
from app.models.document import Document, DocumentMetadata
from app.models.financial import (
    DocumentImport,
    FinancialProfile,
    InsurancePayment,
    Loan,
    LoanPayment,
    Transaction,
)
from app.models.insurance import InsuranceProfile
from app.models.investment import Holding, InvestmentProfile, Portfolio, Trade
from app.models.recommendation import Recommendation
from app.models.user import User, UserProfile
from app.utils.logging import get_logger

logger = get_logger(__name__)


def erase_user(db: Session, user_id: int) -> Dict[str, int]:
    """Delete a user and all their data. Returns a per-table deletion count.

    Ordered so every child row is removed before its parent:
    loan_payments → loans, holdings/trades → portfolios,
    document_metadata → documents, then all remaining user-owned tables, and
    finally the user row itself.
    """
    counts: Dict[str, int] = {}

    def _run(label: str, stmt) -> None:
        counts[label] = db.execute(stmt).rowcount or 0

    # ---- grandchildren (reference rows that themselves reference the user) --
    loan_ids = select(Loan.id).where(Loan.user_id == user_id)
    _run("loan_payments", delete(LoanPayment).where(LoanPayment.loan_id.in_(loan_ids)))

    portfolio_ids = select(Portfolio.id).where(Portfolio.user_id == user_id)
    _run("holdings", delete(Holding).where(Holding.portfolio_id.in_(portfolio_ids)))
    _run("trades", delete(Trade).where(Trade.portfolio_id.in_(portfolio_ids)))

    document_ids = select(Document.id).where(Document.user_id == user_id)
    _run(
        "document_metadata",
        delete(DocumentMetadata).where(DocumentMetadata.document_id.in_(document_ids)),
    )

    # ---- direct children (user_id FK) --------------------------------------
    _run("loans", delete(Loan).where(Loan.user_id == user_id))
    _run("portfolios", delete(Portfolio).where(Portfolio.user_id == user_id))
    _run("documents", delete(Document).where(Document.user_id == user_id))
    _run("document_imports", delete(DocumentImport).where(DocumentImport.user_id == user_id))
    _run("insurance_payments", delete(InsurancePayment).where(InsurancePayment.user_id == user_id))
    _run("transactions", delete(Transaction).where(Transaction.user_id == user_id))
    _run("financial_profiles", delete(FinancialProfile).where(FinancialProfile.user_id == user_id))
    _run("investment_profiles", delete(InvestmentProfile).where(InvestmentProfile.user_id == user_id))
    _run("insurance_profiles", delete(InsuranceProfile).where(InsuranceProfile.user_id == user_id))
    _run("recommendations", delete(Recommendation).where(Recommendation.user_id == user_id))
    _run("notifications", delete(Notification).where(Notification.user_id == user_id))
    _run("consents", delete(Consent).where(Consent.user_id == user_id))
    _run("agent_runs", delete(AgentRun).where(AgentRun.user_id == user_id))
    _run("audit_logs", delete(AuditLog).where(AuditLog.user_id == user_id))
    _run("user_profiles", delete(UserProfile).where(UserProfile.user_id == user_id))

    # ---- the account itself -------------------------------------------------
    _run("users", delete(User).where(User.id == user_id))

    db.commit()
    total = sum(counts.values())
    logger.info("Erased user %s (%s rows across %s tables).", user_id, total, len(counts))
    return counts
