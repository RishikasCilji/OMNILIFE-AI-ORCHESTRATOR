"""Recommendation router: list, and the human-in-the-loop review workflow."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.recommendation import RecommendationOut, ReviewAction
from app.security.auth import get_current_user, require_role
from app.services import audit_service, recommendation_service

router = APIRouter(prefix="/recommendations", tags=["recommendations"])

# review action -> stored status
_ACTION_STATUS = {
    "approve": "approved",
    "reject": "rejected",
    "dismiss": "dismissed",
    "reviewed": "reviewed",
}


@router.get("", response_model=List[RecommendationOut])
def list_recommendations(
    include_all: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if include_all:
        return recommendation_service.list_all(db, user.id)
    return recommendation_service.list_active(db, user.id)


@router.get("/pending-review", response_model=List[RecommendationOut])
def pending_review(
    user: User = Depends(require_role("reviewer", "admin")),
    db: Session = Depends(get_db),
):
    """Reviewer/admin view of recommendations flagged for human review."""
    return recommendation_service.list_pending_review(db)


@router.post("/{rec_id}/review", response_model=RecommendationOut)
def review(
    rec_id: int,
    payload: ReviewAction,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = recommendation_service.get(db, rec_id)
    if rec is None:
        raise HTTPException(404, "Recommendation not found.")
    # Owners may dismiss their own; approve/reject require reviewer/admin.
    if payload.action in ("approve", "reject") and user.role not in ("reviewer", "admin"):
        raise HTTPException(403, "Only a reviewer or admin can approve/reject.")
    if payload.action == "dismiss" and rec.user_id != user.id and user.role not in (
        "reviewer",
        "admin",
    ):
        raise HTTPException(403, "You can only dismiss your own recommendations.")

    updated = recommendation_service.set_status(db, rec_id, _ACTION_STATUS[payload.action])
    db.commit()
    db.refresh(updated)
    audit_service.log_action(
        db,
        user_id=user.id,
        agent=rec.agent,
        action=f"recommendation.{payload.action}",
        detail={"rec_id": rec_id, "note": payload.note or ""},
    )
    db.commit()
    return updated
