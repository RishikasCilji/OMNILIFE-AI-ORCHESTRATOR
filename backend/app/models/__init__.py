"""Aggregate model imports so ``Base.metadata`` sees every table."""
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
from app.models.scheme import Scheme
from app.models.user import User, UserProfile

__all__ = [
    "User",
    "UserProfile",
    "Consent",
    "FinancialProfile",
    "Transaction",
    "Loan",
    "LoanPayment",
    "InsurancePayment",
    "DocumentImport",
    "InvestmentProfile",
    "Portfolio",
    "Holding",
    "Trade",
    "InsuranceProfile",
    "Scheme",
    "Document",
    "DocumentMetadata",
    "Recommendation",
    "AgentRun",
    "AuditLog",
    "Notification",
]
