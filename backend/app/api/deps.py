"""Shared API dependencies and get-or-create helpers.

These helpers lazily create the per-user rows (profile, financial profile,
portfolio) the first time they are needed, so the rest of the API can assume
they exist. Also exposes ``require_consent`` — a dependency factory that
enforces explicit, purpose-scoped consent before any analysis/processing.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.consent import Consent
from app.models.financial import FinancialProfile
from app.models.investment import InvestmentProfile, Portfolio
from app.models.user import User, UserProfile
from app.security.auth import get_current_user

# Granting this umbrella purpose satisfies any per-domain consent check.
MASTER_CONSENT = "data_processing"


def has_consent(db: Session, user_id: int, purpose: str) -> bool:
    """True if the user has an active grant for ``purpose`` (or the umbrella)."""
    row = db.scalar(
        select(Consent).where(
            Consent.user_id == user_id,
            Consent.purpose.in_([purpose, MASTER_CONSENT]),
            Consent.granted.is_(True),
        )
    )
    return row is not None


def require_consent(purpose: str):
    """Dependency factory: 403 unless the user granted ``purpose`` consent.

    Privacy by design (spec section 13): the system performs no analysis or
    processing of a user's data until they have explicitly opted in for that
    purpose. Consent is revocable, so this is re-checked on every request.
    """

    def _checker(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        if not has_consent(db, user.id, purpose):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Consent required for '{purpose}'. Grant it under Consent "
                    "settings before requesting this analysis."
                ),
            )
        return user

    return _checker


def get_or_create_profile(db: Session, user_id: int) -> UserProfile:
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    if profile is None:
        profile = UserProfile(user_id=user_id)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


def get_or_create_financial(db: Session, user_id: int) -> FinancialProfile:
    fp = db.scalar(select(FinancialProfile).where(FinancialProfile.user_id == user_id))
    if fp is None:
        fp = FinancialProfile(user_id=user_id)
        db.add(fp)
        db.commit()
        db.refresh(fp)
    return fp


def get_or_create_investment_profile(db: Session, user_id: int) -> InvestmentProfile:
    ip = db.scalar(select(InvestmentProfile).where(InvestmentProfile.user_id == user_id))
    if ip is None:
        ip = InvestmentProfile(user_id=user_id)
        db.add(ip)
        db.commit()
        db.refresh(ip)
    return ip


def get_or_create_portfolio(db: Session, user_id: int) -> Portfolio:
    pf = db.scalar(select(Portfolio).where(Portfolio.user_id == user_id))
    if pf is None:
        pf = Portfolio(user_id=user_id)
        db.add(pf)
        db.commit()
        db.refresh(pf)
    return pf
