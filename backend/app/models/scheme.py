"""Government scheme knowledge-base model (also indexed by the RAG layer).

Every record carries provenance: where its details came from (``source_urls``),
when they were last checked against the official source (``last_verified`` —
null when not verified), when a maintainer last reviewed the record
(``last_reviewed``) and an explicit ``verification_status``. Details that could
not be confirmed are listed in ``unverified_fields`` rather than guessed.
"""
from datetime import date
from typing import Optional

from sqlalchemy import Date, Float, Integer, String, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class Scheme(Base, TimestampMixin):
    __tablename__ = "schemes"

    id: Mapped[int] = mapped_column(primary_key=True)
    scheme_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    scheme_name: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(64), index=True)
    # central | state
    scheme_level: Mapped[Optional[str]] = mapped_column(String(16), default=None)
    issuing_authority: Mapped[Optional[str]] = mapped_column(String(255), default=None)
    state: Mapped[str] = mapped_column(String(64), default="All India", index=True)
    target_group: Mapped[Optional[str]] = mapped_column(String(255), default=None)
    # Normalized beneficiary tags (student, farmer, women, senior_citizen, …).
    beneficiary_groups: Mapped[Optional[list]] = mapped_column(JSON, default=None)

    minimum_age: Mapped[Optional[int]] = mapped_column(Integer, default=None)
    maximum_age: Mapped[Optional[int]] = mapped_column(Integer, default=None)
    income_limit: Mapped[Optional[float]] = mapped_column(Float, default=None)
    # annual_family | annual_individual | monthly_individual (how income_limit is measured)
    income_limit_basis: Mapped[Optional[str]] = mapped_column(String(32), default=None)
    occupation: Mapped[Optional[str]] = mapped_column(String(128), default=None)
    education_requirement: Mapped[Optional[str]] = mapped_column(String(128), default=None)
    gender_requirement: Mapped[Optional[str]] = mapped_column(String(32), default=None)
    # Social categories the scheme is restricted to (e.g. ["sc", "st"]); null = any.
    social_categories: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    # Optional extra deterministic rules, e.g. {"any_of": [{"field": "gender", "eq": "female"}, ...]}.
    eligibility_rules: Mapped[Optional[dict]] = mapped_column(JSON, default=None)
    # Conditions a simple profile cannot check (BPL status, landholding, …) —
    # shown as "verify officially", never silently assumed met.
    conditions_to_verify: Mapped[Optional[list]] = mapped_column(JSON, default=None)

    eligibility_text: Mapped[Optional[str]] = mapped_column(Text, default=None)
    benefits: Mapped[Optional[str]] = mapped_column(Text, default=None)
    limitations: Mapped[Optional[str]] = mapped_column(Text, default=None)
    documents_required: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    application_method: Mapped[Optional[str]] = mapped_column(Text, default=None)
    official_source: Mapped[Optional[str]] = mapped_column(String(255), default=None)
    application_url: Mapped[Optional[str]] = mapped_column(String(255), default=None)
    source_urls: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    # verified | partially_verified | unverified
    verification_status: Mapped[Optional[str]] = mapped_column(String(32), default=None)
    unverified_fields: Mapped[Optional[list]] = mapped_column(JSON, default=None)
    last_verified: Mapped[Optional[date]] = mapped_column(Date, default=None)
    last_reviewed: Mapped[Optional[date]] = mapped_column(Date, default=None)
    keywords: Mapped[Optional[str]] = mapped_column(Text, default=None)
