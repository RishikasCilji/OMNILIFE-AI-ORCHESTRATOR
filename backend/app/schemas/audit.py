"""Audit, agent-run trace, and notification schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel

from app.schemas.common import ORMModel


class AgentRunOut(ORMModel):
    id: int
    request_id: str
    user_id: Optional[int] = None
    agent_name: str
    input_summary: Optional[str] = None
    tools_used: Optional[List[str]] = None
    rag_sources: Optional[List[str]] = None
    decision: Optional[str] = None
    confidence: float
    execution_time_ms: int
    human_override: bool
    status: str
    created_at: datetime


class AuditLogOut(ORMModel):
    id: int
    request_id: Optional[str] = None
    user_id: Optional[int] = None
    agent: Optional[str] = None
    action: str
    status: str
    detail: Optional[Any] = None
    created_at: datetime


class NotificationOut(ORMModel):
    id: int
    user_id: int
    title: str
    message: str
    level: str
    category: Optional[str] = None
    read: bool
    dismissed: bool
    created_at: datetime
