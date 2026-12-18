"""Notification router: list, mark read, dismiss."""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.audit import Notification
from app.models.user import User
from app.schemas.audit import NotificationOut
from app.security.auth import get_current_user
from app.services import audit_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _owned(db: Session, notification_id: int, user_id: int) -> Notification:
    note = db.get(Notification, notification_id)
    if note is None or note.user_id != user_id:
        raise HTTPException(404, "Notification not found.")
    return note


@router.get("", response_model=List[NotificationOut])
def list_notifications(
    include_dismissed: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return audit_service.list_notifications(db, user.id, include_dismissed=include_dismissed)


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = _owned(db, notification_id, user.id)
    note.read = True
    db.commit()
    db.refresh(note)
    return note


@router.post("/{notification_id}/dismiss", response_model=NotificationOut)
def dismiss(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = _owned(db, notification_id, user.id)
    note.dismissed = True
    note.read = True
    db.commit()
    db.refresh(note)
    return note


@router.post("/read-all")
def mark_all_read(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    notes = audit_service.list_notifications(db, user.id, include_dismissed=True)
    count = 0
    for note in notes:
        if not note.read:
            note.read = True
            count += 1
    db.commit()
    return {"marked_read": count}
