"""Investment router: profile, synthetic quotes, paper-trading, SIP calculator.

This is a SIMULATION only — no real orders, no real money, no market feed.
"""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.investment_agent import investment_agent
from app.api.deps import (
    get_or_create_investment_profile,
    get_or_create_portfolio,
    require_consent,
)
from app.database import get_db
from app.models.investment import Holding, Trade
from app.models.user import User
from app.schemas.common import DISCLAIMER
from app.schemas.investment import (
    HoldingOut,
    InvestmentProfileIn,
    InvestmentProfileOut,
    PortfolioOut,
    QuoteOut,
    SIPRequest,
    SIPResponse,
    TradeOut,
    TradeRequest,
)
from app.security.auth import get_current_user
from app.services import audit_service, market_data
from app.tools import finance_tools

router = APIRouter(prefix="/investment", tags=["investment"])


@router.get("/profile", response_model=InvestmentProfileOut)
def get_profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return InvestmentProfileOut.model_validate(get_or_create_investment_profile(db, user.id))


@router.put("/profile", response_model=InvestmentProfileOut)
def update_profile(
    payload: InvestmentProfileIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = get_or_create_investment_profile(db, user.id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(ip, field, value)
    db.commit()
    db.refresh(ip)
    return InvestmentProfileOut.model_validate(ip)


@router.get("/quotes", response_model=List[QuoteOut])
def quotes(_: User = Depends(get_current_user)):
    return market_data.list_symbols()


@router.get("/portfolio", response_model=PortfolioOut)
def portfolio(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pf = get_or_create_portfolio(db, user.id)
    holdings = db.execute(
        select(Holding).where(Holding.portfolio_id == pf.id)
    ).scalars().all()
    out_holdings: List[HoldingOut] = []
    holdings_value = 0.0
    for h in holdings:
        if h.quantity <= 0:
            continue
        price = market_data.get_quote(h.symbol)
        market_value = round(price * h.quantity, 2)
        holdings_value += market_value
        out_holdings.append(
            HoldingOut(
                symbol=h.symbol,
                quantity=h.quantity,
                avg_price=h.avg_price,
                current_price=price,
                market_value=market_value,
                unrealized_pnl=round((price - h.avg_price) * h.quantity, 2),
            )
        )
    holdings_value = round(holdings_value, 2)
    total_value = round(pf.cash_balance + holdings_value, 2)
    return PortfolioOut(
        cash_balance=round(pf.cash_balance, 2),
        starting_cash=pf.starting_cash,
        holdings=out_holdings,
        holdings_value=holdings_value,
        total_value=total_value,
        total_pnl=round(total_value - pf.starting_cash, 2),
    )


@router.post("/trade", response_model=TradeOut, status_code=201)
def trade(
    payload: TradeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    symbol = payload.symbol.upper()
    if not market_data.is_valid_symbol(symbol):
        raise HTTPException(400, f"Unknown demo symbol '{symbol}'.")
    price = market_data.get_quote(symbol)
    pf = get_or_create_portfolio(db, user.id)
    holding = db.scalar(
        select(Holding).where(Holding.portfolio_id == pf.id, Holding.symbol == symbol)
    )

    if payload.side == "buy":
        cost = round(price * payload.quantity, 2)
        if cost > pf.cash_balance:
            raise HTTPException(400, "Insufficient simulated cash for this trade.")
        pf.cash_balance = round(pf.cash_balance - cost, 2)
        if holding is None:
            holding = Holding(
                portfolio_id=pf.id, symbol=symbol, quantity=payload.quantity, avg_price=price
            )
            db.add(holding)
        else:
            total_qty = holding.quantity + payload.quantity
            holding.avg_price = round(
                (holding.avg_price * holding.quantity + price * payload.quantity) / total_qty, 4
            )
            holding.quantity = total_qty
    else:  # sell
        if holding is None or holding.quantity < payload.quantity:
            raise HTTPException(400, "Not enough units to sell.")
        proceeds = round(price * payload.quantity, 2)
        pf.cash_balance = round(pf.cash_balance + proceeds, 2)
        holding.quantity = round(holding.quantity - payload.quantity, 6)

    trade_row = Trade(
        portfolio_id=pf.id, symbol=symbol, side=payload.side,
        quantity=payload.quantity, price=price,
    )
    db.add(trade_row)
    db.commit()
    db.refresh(trade_row)
    audit_service.log_action(
        db, user_id=user.id, action="investment.trade",
        detail={"symbol": symbol, "side": payload.side, "quantity": payload.quantity},
    )
    db.commit()
    return trade_row


@router.get("/trades", response_model=List[TradeOut])
def trades(
    limit: int = 50,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Paper-trade history for the caller's portfolio, most recent first."""
    pf = get_or_create_portfolio(db, user.id)
    rows = db.execute(
        select(Trade)
        .where(Trade.portfolio_id == pf.id)
        .order_by(Trade.timestamp.desc(), Trade.id.desc())
        .limit(max(1, min(limit, 200)))
    ).scalars().all()
    return list(rows)


@router.post("/sip-calculator", response_model=SIPResponse)
def sip_calculator(payload: SIPRequest, _: User = Depends(get_current_user)) -> SIPResponse:
    projected = finance_tools.sip_future_value(
        payload.monthly, payload.annual_return_pct, payload.years
    )
    return SIPResponse(
        monthly=payload.monthly,
        annual_return_pct=payload.annual_return_pct,
        years=payload.years,
        invested=round(payload.monthly * payload.years * 12, 2),
        projected_value=projected,
        disclaimer=DISCLAIMER,
    )


@router.get("/analyze")
def analyze(
    user: User = Depends(require_consent("financial_analysis")),
    db: Session = Depends(get_db),
) -> dict:
    return investment_agent.run(db, user.id).to_dict()
