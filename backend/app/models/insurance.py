"""Insurance policy profile model."""
from datetime import date
from typing import Optional

from sqlalchemy import Date, Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin


class InsuranceProfile(Base, TimestampMixin):
    __tablename__ = "insurance_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    policy_type: Mapped[str] = mapped_column(String(64), default="term_life")
    coverage_amount: Mapped[float] = mapped_column(Float, default=0.0)
    premium: Mapped[float] = mapped_column(Float, default=0.0)
    provider: Mapped[Optional[str]] = mapped_column(String(128), default=None)
    renewal_date: Mapped[Optional[date]] = mapped_column(Date, default=None)
    # Last 4 characters of the policy number (never the full number) — lets a
    # premium receipt be associated with this policy reliably.
    policy_ref_last4: Mapped[Optional[str]] = mapped_column(String(8), default=None)
    # Set only from a verified premium-payment receipt (never from a notice).
    last_premium_paid_date: Mapped[Optional[date]] = mapped_column(Date, default=None)
