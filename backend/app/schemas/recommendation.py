"""Recommendation schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class RecommendationOut(ORMModel):
    id: int
    user_id: int
    agent: str
    recommendation_type: str
    title: str
    description: str
    reason: Optional[str] = None
    action: Optional[str] = None
    evidence: Optional[Any] = None
    confidence: float
    status: str
    requires_human_review: bool
    severity: str
    created_at: datetime


class ReviewAction(BaseModel):
    # approve | reject | dismiss | reviewed
    action: str = Field(pattern="^(approve|reject|dismiss|reviewed)$")
    note: Optional[str] = None
