"""Synthetic market data (educational simulator only).

NO real market feed is used. Prices are generated deterministically from a
fixed seed and the calendar date so the demo is stable within a day and
reproducible across runs. This satisfies the spec's "no real trading systems"
constraint while still giving the investment simulator realistic-looking data.
"""
from __future__ import annotations

import hashlib
import math
from datetime import date, datetime, timedelta
from typing import Dict, List

# Demo instruments: symbol -> (display name, base price, annual drift, volatility)
_INSTRUMENTS: Dict[str, dict] = {
    "NIFTYBEES": {"name": "Nifty 50 Index ETF (demo)", "base": 250.0, "drift": 0.10, "vol": 0.12},
    "GOLDBEES": {"name": "Gold ETF (demo)", "base": 62.0, "drift": 0.07, "vol": 0.10},
    "TECHFUND": {"name": "Technology Fund (demo)", "base": 145.0, "drift": 0.13, "vol": 0.22},
    "BLUECHIP": {"name": "Bluechip Equity Fund (demo)", "base": 320.0, "drift": 0.11, "vol": 0.16},
    "DEBTFUND": {"name": "Short-term Debt Fund (demo)", "base": 105.0, "drift": 0.06, "vol": 0.03},
    "BALANCED": {"name": "Balanced Hybrid Fund (demo)", "base": 180.0, "drift": 0.09, "vol": 0.09},
}

_SEED = "omnilife-demo-market"


def _noise(symbol: str, day_index: int) -> float:
    """Deterministic pseudo-random value in [-1, 1] for a symbol/day."""
    raw = f"{_SEED}:{symbol}:{day_index}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    # Use first 8 hex chars -> integer -> normalise
    value = int(digest[:8], 16) / 0xFFFFFFFF  # 0..1
    return value * 2 - 1  # -1..1


def list_symbols() -> List[dict]:
    """Return the tradable demo instruments."""
    return [
        {"symbol": sym, "name": meta["name"], "price": get_quote(sym)}
        for sym, meta in _INSTRUMENTS.items()
    ]


def is_valid_symbol(symbol: str) -> bool:
    return symbol.upper() in _INSTRUMENTS


def _price_on(symbol: str, day_index: int) -> float:
    meta = _INSTRUMENTS[symbol.upper()]
    # Smooth drift plus bounded daily noise; kept positive.
    daily_drift = meta["drift"] / 252.0
    trend = meta["base"] * math.exp(daily_drift * day_index)
    wobble = 1 + meta["vol"] * 0.15 * _noise(symbol.upper(), day_index)
    return round(max(1.0, trend * wobble), 2)


def _today_index() -> int:
    epoch = date(2025, 1, 1)
    return (date.today() - epoch).days


def get_quote(symbol: str) -> float:
    """Current synthetic price for ``symbol`` (stable within a calendar day)."""
    if not is_valid_symbol(symbol):
        raise ValueError(f"Unknown demo symbol: {symbol}")
    return _price_on(symbol, _today_index())


def get_history(symbol: str, days: int = 90) -> List[dict]:
    """Return ``days`` of synthetic closing prices ending today."""
    if not is_valid_symbol(symbol):
        raise ValueError(f"Unknown demo symbol: {symbol}")
    end = _today_index()
    start = max(0, end - days + 1)
    out: List[dict] = []
    for idx in range(start, end + 1):
        d = date(2025, 1, 1) + timedelta(days=idx)
        out.append({"date": d.isoformat(), "price": _price_on(symbol, idx)})
    return out


def quote_map() -> Dict[str, float]:
    """Convenience map of symbol -> current price (for valuing a portfolio)."""
    return {sym: get_quote(sym) for sym in _INSTRUMENTS}


def as_of() -> str:
    return datetime.utcnow().isoformat() + "Z"
