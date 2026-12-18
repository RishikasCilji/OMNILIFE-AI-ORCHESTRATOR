"""Audit trail, agent-run traces and user notifications."""
from typing import Optional

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class AgentRun(Base, TimestampMixin):
    """Detailed trace of a single agent (or orchestrator) execution."""

    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), default=None)
    agent_name: Mapped[str] = mapped_column(String(64))
    input_summary: Mapped[Optional[str]] = mapped_column(Text, default=None)
    tools_used: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    rag_sources: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    decision: Mapped[Optional[str]] = mapped_column(Text, default=None)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    execution_time_ms: Mapped[int] = mapped_column(Integer, default=0)
    human_override: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="success")


class AuditLog(Base, TimestampMixin):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(64), index=True, default=None)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), default=None)
    agent: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    action: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), default="ok")
    detail: Mapped[Optional[dict]] = mapped_column(JSON, default=None)


class Notification(Base, TimestampMixin):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(Text)
    # info | success | warning | alert
    level: Mapped[str] = mapped_column(String(16), default="info")
    category: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    dismissed: Mapped[bool] = mapped_column(Boolean, default=False)
