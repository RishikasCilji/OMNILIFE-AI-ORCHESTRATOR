"""Investment profile + paper-trading simulator schemas."""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class InvestmentProfileIn(BaseModel):
    risk_preference: Optional[str] = None  # low | moderate | high
    investment_horizon_years: Optional[int] = Field(default=None, ge=1, le=50)
    monthly_capacity: Optional[float] = Field(default=None, ge=0)
    goals: Optional[dict] = None


class InvestmentProfileOut(ORMModel):
    id: int
    user_id: int
    risk_preference: str
    investment_horizon_years: int
    monthly_capacity: float
    goals: Optional[dict] = None


class QuoteOut(BaseModel):
    symbol: str
    name: str
    price: float


class TradeRequest(BaseModel):
    symbol: str
    side: str = Field(pattern="^(buy|sell)$")
    quantity: float = Field(gt=0)


class TradeOut(ORMModel):
    id: int
    symbol: str
    side: str
    quantity: float
    price: float
    timestamp: datetime


class HoldingOut(BaseModel):
    symbol: str
    quantity: float
    avg_price: float
    current_price: float
    market_value: float
    unrealized_pnl: float


class PortfolioOut(BaseModel):
    cash_balance: float
    starting_cash: float
    holdings: List[HoldingOut]
    holdings_value: float
    total_value: float
    total_pnl: float


class SIPRequest(BaseModel):
    monthly: float = Field(gt=0)
    annual_return_pct: float = Field(ge=0, le=100)
    years: int = Field(gt=0, le=50)


class SIPResponse(BaseModel):
    monthly: float
    annual_return_pct: float
    years: int
    invested: float
    projected_value: float
    disclaimer: str
