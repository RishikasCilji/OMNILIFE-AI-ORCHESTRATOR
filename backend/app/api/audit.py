"""Audit / privacy-transparency router.

Gives each user a readable trail of every agent decision and privacy-relevant
action taken on their behalf (spec sections 15 & 27). Detail payloads were
already redacted at write time, so nothing sensitive is exposed here.
"""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.audit import AgentRunOut, AuditLogOut
from app.security.auth import get_current_user
from app.services import audit_service

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/agent-runs", response_model=List[AgentRunOut])
def agent_runs(
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Traceable record of agent executions for the current user."""
    return audit_service.recent_agent_runs(db, user.id, limit=limit)


@router.get("/logs", response_model=List[AuditLogOut])
def audit_logs(
    limit: int = Query(100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Privacy/security action log for the current user."""
    return audit_service.recent_audit_logs(db, user.id, limit=limit)
