"""Audit + notification service.

Records an explainable trail of every agent run and privacy-relevant action.
All detail payloads are passed through the logging redactor so no PII or
secrets are ever persisted in the audit trail (spec sections 15 & 27).
"""
from __future__ import annotations

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AgentRun, AuditLog, Notification
from app.utils.logging import get_logger, redact

logger = get_logger(__name__)


def log_agent_run(
    db: Session,
    *,
    request_id: str,
    user_id: int,
    agent_name: str,
    input_summary: str = "",
    tools_used: Optional[list] = None,
    rag_sources: Optional[list] = None,
    decision: str = "",
    confidence: float = 0.0,
    execution_time_ms: int = 0,
    human_override: bool = False,
    status: str = "completed",
) -> AgentRun:
    """Persist a single agent execution record.

    ``input_summary`` and ``decision`` are free text that may echo a user's
    query, so both are passed through the PII redactor before storage — the
    audit trail never retains raw PII (spec sections 15 & 27).
    """
    run = AgentRun(
        request_id=request_id,
        user_id=user_id,
        agent_name=agent_name,
        input_summary=redact(input_summary or "")[:500],
        tools_used=tools_used or [],
        rag_sources=rag_sources or [],
        decision=redact(decision or "")[:500],
        confidence=round(float(confidence), 4),
        execution_time_ms=int(execution_time_ms),
        human_override=human_override,
        status=status,
    )
    db.add(run)
    db.flush()
    return run


def log_action(
    db: Session,
    *,
    request_id: str = "",
    user_id: Optional[int] = None,
    agent: str = "system",
    action: str,
    status: str = "ok",
    detail: Optional[dict] = None,
) -> AuditLog:
    """Persist a privacy/security-relevant action (detail is redacted)."""
    entry = AuditLog(
        request_id=request_id,
        user_id=user_id,
        agent=agent,
        action=action,
        status=status,
        detail=redact(detail or {}),
    )
    db.add(entry)
    db.flush()
    return entry


def recent_agent_runs(db: Session, user_id: int, limit: int = 50) -> List[AgentRun]:
    stmt = (
        select(AgentRun)
        .where(AgentRun.user_id == user_id)
        .order_by(AgentRun.created_at.desc())
        .limit(limit)
    )
    return list(db.execute(stmt).scalars().all())


def recent_audit_logs(db: Session, user_id: int, limit: int = 100) -> List[AuditLog]:
    stmt = (
        select(AuditLog)
        .where(AuditLog.user_id == user_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    )
    return list(db.execute(stmt).scalars().all())


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
def create_notification(
    db: Session,
    *,
    user_id: int,
    title: str,
    message: str,
    level: str = "info",
    category: str = "general",
) -> Notification:
    note = Notification(
        user_id=user_id,
        title=title[:200],
        message=message[:1000],
        level=level,
        category=category,
    )
    db.add(note)
    db.flush()
    return note


def list_notifications(
    db: Session, user_id: int, include_dismissed: bool = False
) -> List[Notification]:
    stmt = select(Notification).where(Notification.user_id == user_id)
    if not include_dismissed:
        stmt = stmt.where(Notification.dismissed.is_(False))
    stmt = stmt.order_by(Notification.created_at.desc())
    return list(db.execute(stmt).scalars().all())
