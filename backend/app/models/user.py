"""User account and unified profile models."""
from typing import Optional

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[Optional[str]] = mapped_column(String(255), default=None)
    # Role-based access control: user | reviewer | admin
    role: Mapped[str] = mapped_column(String(32), default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class UserProfile(Base, TimestampMixin):
    """Non-sensitive eligibility / demographic attributes used across agents."""

    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, unique=True)

    age: Mapped[Optional[int]] = mapped_column(Integer, default=None)
    age_range: Mapped[Optional[str]] = mapped_column(String(32), default=None)
    gender: Mapped[Optional[str]] = mapped_column(String(32), default=None)
    # Primary occupation (legacy single field, kept = occupations[0] for compatibility).
    occupation: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    # All occupations the user holds simultaneously (e.g. ["student", "freelancer"]).
    occupations: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    employment_type: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    income_range: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    annual_income: Mapped[Optional[float]] = mapped_column(Float, default=None)
    state: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    education_status: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    family_size: Mapped[Optional[int]] = mapped_column(Integer, default=None)
    dependents: Mapped[Optional[int]] = mapped_column(Integer, default=None)

    # Optional / voluntary eligibility attributes
    student_status: Mapped[bool] = mapped_column(Boolean, default=False)
    disability_status: Mapped[bool] = mapped_column(Boolean, default=False)
    business_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    farmer: Mapped[bool] = mapped_column(Boolean, default=False)
    gig_worker: Mapped[bool] = mapped_column(Boolean, default=False)
    social_category: Mapped[Optional[str]] = mapped_column(String(32), default=None)

    persona: Mapped[Optional[str]] = mapped_column(String(64), default=None)
    consent_status: Mapped[bool] = mapped_column(Boolean, default=False)
    # Provenance per attribute: {"state": {"source": "user"}, "age": {"source":
    # "document", "document_id": 12}}. A document-derived value is only ever
    # written after the user explicitly confirms it.
    field_sources: Mapped[Optional[dict]] = mapped_column(JSON, default=None)
