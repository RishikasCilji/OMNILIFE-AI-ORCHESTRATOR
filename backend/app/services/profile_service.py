"""Profile updates that come from documents — always explicit, always tracked.

A document never silently changes the user's profile. Values extracted from a
document become *candidates*; the user confirms them, and only then are they
written — recorded in ``UserProfile.field_sources`` as ``document``-sourced so a
later uncertain extraction can never quietly replace a user-confirmed value.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple, TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.base import utcnow
from app.models.user import UserProfile
from app.services import kyc_service
from app.utils.logging import get_logger

if TYPE_CHECKING:  # avoids a circular import at runtime
    from app.models.document import Document, DocumentMetadata

logger = get_logger(__name__)

# Which profile attributes a document may propose, and how to validate them.
_APPLICABLE = {
    "age": "int",
    "gender": "choice:male,female,other",
    "state": "text",
    "annual_income": "amount",
    "employment_type": "choice:salaried,self_employed,gig,student,retired,homemaker,unemployed",
}


def _coerce(field: str, value) -> Tuple[bool, object]:
    rule = _APPLICABLE[field]
    if rule == "int":
        try:
            age = int(value)
        except (TypeError, ValueError):
            return False, "not a number"
        return (0 <= age <= 120), age
    if rule.startswith("choice:"):
        allowed = rule.split(":", 1)[1].split(",")
        low = str(value).strip().lower()
        return (low in allowed), low
    if rule == "amount":
        try:
            amount = float(value)
        except (TypeError, ValueError):
            return False, "not a number"
        return (amount >= 0), round(amount, 2)
    text = str(value).strip()
    return bool(text) and len(text) <= 64, text


def apply_document_attributes(
    db: Session, user_id: int, document: "Document", meta: Optional["DocumentMetadata"],
    fields: Dict[str, object],
) -> dict:
    """Write the user-confirmed, document-evidenced attributes to the profile.

    Only fields that the document actually supports (its candidates) and that
    validate are applied; everything else is reported back in ``rejected``.
    """
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    if profile is None:
        profile = UserProfile(user_id=user_id)
        db.add(profile)
        db.flush()

    supported = {c["field"]: c for c in kyc_service.profile_candidates(meta)}
    applied: Dict[str, object] = {}
    rejected: Dict[str, str] = {}
    sources = dict(profile.field_sources or {})

    for field, raw in (fields or {}).items():
        if field not in _APPLICABLE:
            rejected[field] = "not a supported profile attribute"
            continue
        if field not in supported:
            rejected[field] = "this document does not evidence this attribute"
            continue
        ok, value = _coerce(field, raw)
        if not ok:
            rejected[field] = f"invalid value ({value})" if isinstance(value, str) else "invalid value"
            continue
        previous = getattr(profile, field, None)
        setattr(profile, field, value)
        sources[field] = {
            "source": "document",
            "document_id": document.id,
            "basis": supported[field].get("basis"),
            "estimate": supported[field].get("estimate", False),
            "confirmed_at": utcnow().replace(tzinfo=None).isoformat(timespec="seconds"),
            "previous_value": None if previous is None else str(previous),
        }
        applied[field] = value

    if "age" in applied and profile.age is not None:
        profile.age_range = _age_range(profile.age)
    profile.field_sources = sources
    db.flush()
    logger.info("Applied %d document-confirmed profile attribute(s) for user %s.", len(applied), user_id)
    return {
        "profile": _serialize(profile),
        "applied": applied,
        "rejected": rejected,
        "sourced_from_document": document.id,
    }


def _serialize(profile: UserProfile) -> dict:
    return {
        "age": profile.age, "age_range": profile.age_range, "gender": profile.gender,
        "occupation": profile.occupation, "occupations": profile.occupations,
        "employment_type": profile.employment_type, "annual_income": profile.annual_income,
        "state": profile.state, "social_category": profile.social_category,
        "student_status": profile.student_status, "farmer": profile.farmer,
        "gig_worker": profile.gig_worker, "business_owner": profile.business_owner,
        "disability_status": profile.disability_status,
        "field_sources": profile.field_sources or {},
    }


def _age_range(age: int) -> str:
    for threshold, label in [(18, "<18"), (25, "18-24"), (35, "25-34"), (45, "35-44"),
                             (60, "45-59"), (200, "60+")]:
        if age < threshold:
            return label
    return "unknown"
