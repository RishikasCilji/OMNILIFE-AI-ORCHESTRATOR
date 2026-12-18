"""Recommendation persistence service.

Agents produce structured recommendation dicts; this service stores them,
lists active ones, and supports the human-in-the-loop review workflow
(dismiss / approve / reject) required by the spec.
"""
from __future__ import annotations

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.recommendation import Recommendation


def save_recommendations(
    db: Session, user_id: int, agent: str, items: List[dict]
) -> List[Recommendation]:
    """Persist a batch of recommendation dicts from an agent run."""
    saved: List[Recommendation] = []
    for item in items:
        rec = Recommendation(
            user_id=user_id,
            agent=agent,
            recommendation_type=item.get("type", "insight"),
            title=item.get("title", "")[:200],
            description=item.get("description", ""),
            reason=item.get("reason", ""),
            action=item.get("action", ""),
            evidence=item.get("evidence", {}),
            confidence=round(float(item.get("confidence", 0.0)), 4),
            requires_human_review=bool(item.get("requires_human_review", False)),
            severity=item.get("severity", "info"),
        )
        db.add(rec)
        saved.append(rec)
    db.flush()
    return saved


def list_active(db: Session, user_id: int) -> List[Recommendation]:
    stmt = (
        select(Recommendation)
        .where(Recommendation.user_id == user_id, Recommendation.status == "active")
        .order_by(Recommendation.created_at.desc())
    )
    return list(db.execute(stmt).scalars().all())


def list_all(db: Session, user_id: int, limit: int = 200) -> List[Recommendation]:
    stmt = (
        select(Recommendation)
        .where(Recommendation.user_id == user_id)
        .order_by(Recommendation.created_at.desc())
        .limit(limit)
    )
    return list(db.execute(stmt).scalars().all())


def list_pending_review(db: Session, limit: int = 200) -> List[Recommendation]:
    """For reviewers/admins: recommendations flagged for human review."""
    stmt = (
        select(Recommendation)
        .where(
            Recommendation.requires_human_review.is_(True),
            Recommendation.status == "active",
        )
        .order_by(Recommendation.created_at.desc())
        .limit(limit)
    )
    return list(db.execute(stmt).scalars().all())


def get(db: Session, rec_id: int) -> Optional[Recommendation]:
    return db.get(Recommendation, rec_id)


def set_status(db: Session, rec_id: int, status: str) -> Optional[Recommendation]:
    rec = db.get(Recommendation, rec_id)
    if rec is None:
        return None
    rec.status = status
    db.flush()
    return rec
