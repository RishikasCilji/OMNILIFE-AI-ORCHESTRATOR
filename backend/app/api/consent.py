"""Consent router: explicit, revocable, purpose-scoped consent."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_or_create_profile
from app.database import get_db
from app.models.consent import Consent
from app.models.user import User
from app.schemas.profile import ConsentIn, ConsentOut
from app.security.auth import get_current_user
from app.services import audit_service

router = APIRouter(prefix="/consent", tags=["consent"])

# Purposes the prototype asks consent for (transparent + minimal).
CONSENT_PURPOSES = [
    {"key": "data_processing", "label": "Process my profile data for analysis"},
    {"key": "financial_analysis", "label": "Analyse my (synthetic) financial data"},
    {"key": "document_processing", "label": "Temporarily process KYC documents (masked, then purged)"},
    {"key": "scheme_matching", "label": "Match me to government schemes"},
]


@router.get("/purposes")
def list_purposes() -> dict:
    return {"purposes": CONSENT_PURPOSES}


@router.get("", response_model=List[ConsentOut])
def list_consents(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> List[Consent]:
    return list(
        db.execute(select(Consent).where(Consent.user_id == user.id)).scalars().all()
    )


@router.post("", response_model=ConsentOut)
def set_consent(
    payload: ConsentIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Consent:
    consent = db.scalar(
        select(Consent).where(
            Consent.user_id == user.id, Consent.purpose == payload.purpose
        )
    )
    if consent is None:
        consent = Consent(user_id=user.id, purpose=payload.purpose, granted=payload.granted)
        db.add(consent)
    else:
        consent.granted = payload.granted

    # Reflect a coarse overall consent flag on the profile.
    profile = get_or_create_profile(db, user.id)
    any_granted = db.scalar(
        select(Consent).where(Consent.user_id == user.id, Consent.granted.is_(True))
    )
    profile.consent_status = bool(any_granted) or payload.granted
    db.commit()
    db.refresh(consent)
    audit_service.log_action(
        db,
        user_id=user.id,
        action="consent.set",
        detail={"purpose": payload.purpose, "granted": payload.granted},
    )
    db.commit()
    return consent
