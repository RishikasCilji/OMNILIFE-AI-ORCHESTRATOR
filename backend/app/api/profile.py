"""Profile router: unified user profile + financial profile."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_or_create_financial, get_or_create_profile
from app.database import get_db
from app.models.base import utcnow
from app.models.user import User
from app.schemas.profile import (
    FinancialProfileIn,
    FinancialProfileOut,
    UserProfileIn,
    UserProfileOut,
)
from app.security.auth import get_current_user
from app.services import audit_service, privacy_service

router = APIRouter(prefix="/profile", tags=["profile"])

# How many occupations one profile may hold (keeps the matcher bounded).
MAX_OCCUPATIONS = 12

# One or two words per occupation, letters first; normalizes case/spacing.
_OCCUPATION_RE = re.compile(r"^[A-Za-z][A-Za-z /&.'\-]{1,48}$")


@router.get("", response_model=UserProfileOut)
def get_profile(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> UserProfileOut:
    return UserProfileOut.model_validate(get_or_create_profile(db, user.id))


def _normalize_occupations(values) -> list:
    """Trim, drop empties, drop non-occupation text, and de-duplicate (case-insensitive)."""
    seen: set = set()
    out: list = []
    for value in values or []:
        label = " ".join(str(value).split()).strip()
        if not label or not _OCCUPATION_RE.match(label):
            continue
        key = label.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(label[:64])
        if len(out) >= MAX_OCCUPATIONS:
            break
    return out


@router.put("", response_model=UserProfileOut)
def update_profile(
    payload: UserProfileIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileOut:
    profile = get_or_create_profile(db, user.id)
    data = payload.model_dump(exclude_unset=True)

    # Occupations: a user may hold several at once. Keep the legacy single
    # ``occupation`` field in sync with the first entry so nothing else breaks.
    occupations = data.pop("occupations", None)
    occupation = data.pop("occupation", None)

    for field, value in data.items():
        setattr(profile, field, value)
    # Every field the user edits here is user-provided (documents never write
    # these values without the user confirming them in the Documents module).
    sources = dict(profile.field_sources or {})
    for field in list(data) + ([] if occupations is None else ["occupations"]):
        sources[field] = {"source": "user", "updated_at": utcnow().replace(tzinfo=None).isoformat(timespec="seconds")}
    profile.field_sources = sources

    if occupations is not None:
        norm_list = _normalize_occupations(occupations)
        profile.occupations = norm_list
        profile.occupation = norm_list[0] if norm_list else (occupation or None)
        sources["occupation"] = sources["occupations"]
    elif occupation is not None:
        merged = [occupation] + list(profile.occupations or [])
        norm_list = _normalize_occupations(merged)
        profile.occupations = norm_list or None
        profile.occupation = norm_list[0] if norm_list else None

    # Keep a coarse age_range for eligibility display without exposing exact age.
    if profile.age is not None:
        profile.age_range = _age_range(profile.age)
    db.commit()
    db.refresh(profile)
    audit_service.log_action(db, user_id=user.id, action="profile.update")
    db.commit()
    return UserProfileOut.model_validate(profile)


@router.get("/financial", response_model=FinancialProfileOut)
def get_financial(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> FinancialProfileOut:
    return FinancialProfileOut.model_validate(get_or_create_financial(db, user.id))


@router.put("/financial", response_model=FinancialProfileOut)
def update_financial(
    payload: FinancialProfileIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FinancialProfileOut:
    fp = get_or_create_financial(db, user.id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(fp, field, value)
    db.commit()
    db.refresh(fp)
    audit_service.log_action(db, user_id=user.id, action="financial_profile.update")
    db.commit()
    return FinancialProfileOut.model_validate(fp)


@router.delete("")
def erase_account(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    """Right to erasure (spec section 13): delete the account and ALL its data.

    Every row the user owns is removed in foreign-key-safe order and the user
    row itself is deleted, after which the caller's JWT no longer resolves to a
    user (subsequent requests return 401). This is irreversible; the deletion is
    recorded only in the application log, never as a DB audit row (those rows are
    being erased too).
    """
    counts = privacy_service.erase_user(db, user.id)
    return {
        "status": "erased",
        "message": "Your account and all associated data have been permanently deleted.",
        "deleted": counts,
    }


def _age_range(age: int) -> str:
    buckets = [(18, "<18"), (25, "18-24"), (35, "25-34"), (45, "35-44"),
               (60, "45-59"), (200, "60+")]
    for threshold, label in buckets:
        if age < threshold:
            return label
    return "unknown"
