"""Recommendation model — the evidence-aware output unit of the system."""
from typing import Optional

from sqlalchemy import Boolean, Float, ForeignKey, String, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class Recommendation(Base, TimestampMixin):
    __tablename__ = "recommendations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    agent: Mapped[str] = mapped_column(String(64))
    recommendation_type: Mapped[str] = mapped_column(String(64), default="insight")
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    reason: Mapped[Optional[str]] = mapped_column(Text, default=None)
    action: Mapped[Optional[str]] = mapped_column(Text, default=None)
    evidence: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    # active | dismissed | reviewed | approved | rejected
    status: Mapped[str] = mapped_column(String(32), default="active")
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=False)
    severity: Mapped[str] = mapped_column(String(16), default="info")
