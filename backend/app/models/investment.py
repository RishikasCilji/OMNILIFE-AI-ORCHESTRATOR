"""Investment profile and paper-trading simulator models."""
from datetime import datetime
from typing import Optional

from sqlalchemy import Float, ForeignKey, Integer, String, JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, utcnow


class InvestmentProfile(Base, TimestampMixin):
    __tablename__ = "investment_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, unique=True)
    risk_preference: Mapped[str] = mapped_column(String(32), default="moderate")
    investment_horizon_years: Mapped[int] = mapped_column(Integer, default=5)
    monthly_capacity: Mapped[float] = mapped_column(Float, default=0.0)
    goals: Mapped[Optional[dict]] = mapped_column(JSON, default=None)


class Portfolio(Base, TimestampMixin):
    """A paper-trading portfolio (simulation only — no real money)."""

    __tablename__ = "portfolios"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, unique=True)
    cash_balance: Mapped[float] = mapped_column(Float, default=100000.0)
    starting_cash: Mapped[float] = mapped_column(Float, default=100000.0)


class Holding(Base):
    __tablename__ = "holdings"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(32))
    quantity: Mapped[float] = mapped_column(Float, default=0.0)
    avg_price: Mapped[float] = mapped_column(Float, default=0.0)


class Trade(Base):
    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(32))
    side: Mapped[str] = mapped_column(String(8))  # buy | sell
    quantity: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    timestamp: Mapped[datetime] = mapped_column(default=utcnow)
