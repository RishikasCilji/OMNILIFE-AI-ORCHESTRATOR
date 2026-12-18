"""Generate synthetic demo users, profiles and financial histories.

Run:  python scripts/generate_demo_data.py

ALL data is fake and generated locally — no real people, accounts or money.
Creates a set of fixed demo accounts (predictable logins) plus a batch of
random users spread across ten personas so every agent has data to analyse.
Each demo user is granted the standard consents so the consent-gated analysis
endpoints work out of the box.

Shared demo password for every generated account: ``demo123``
"""
from __future__ import annotations

import os
import random
import sys
from datetime import date, timedelta
from typing import Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import delete, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.database import SessionLocal, init_db  # noqa: E402
from app.models.consent import Consent  # noqa: E402
from app.models.document import Document, DocumentMetadata  # noqa: E402
from app.models.financial import (  # noqa: E402
    DocumentImport,
    FinancialProfile,
    InsurancePayment,
    Loan,
    LoanPayment,
    Transaction,
)
from app.models.insurance import InsuranceProfile  # noqa: E402
from app.models.investment import Holding, InvestmentProfile, Portfolio, Trade  # noqa: E402
from app.models.user import User, UserProfile  # noqa: E402
from app.security.auth import hash_password  # noqa: E402
from app.tools import finance_tools  # noqa: E402

try:
    from faker import Faker

    _fake = Faker("en_IN")
    Faker.seed(42)
except Exception:  # noqa: BLE001 - faker is core, but stay safe
    _fake = None

random.seed(42)

DEMO_PASSWORD = "demo123"
_STATES = ["Maharashtra", "Karnataka", "Tamil Nadu", "Uttar Pradesh", "Gujarat", "West Bengal"]

# Each persona defines demographics + a financial shape used to synthesise data.
PERSONAS: Dict[str, dict] = {
    "freelancer": {
        "occupation": "freelancer", "employment_type": "self_employed",
        "age": (26, 38), "income": (55000, 95000), "volatility": "high",
        "gig_worker": True, "expense_ratio": (0.55, 0.75),
        "insurance": True, "invest": True, "loan": None,
    },
    "salaried_stable": {
        "occupation": "software engineer", "employment_type": "salaried",
        "age": (28, 45), "income": (70000, 140000), "volatility": "low",
        "expense_ratio": (0.45, 0.6), "insurance": True, "invest": True,
        "loan": "home",
    },
    "student": {
        "occupation": "student", "employment_type": "student",
        "age": (18, 24), "income": (0, 12000), "volatility": "low",
        "student_status": True, "expense_ratio": (0.6, 0.9),
        "insurance": False, "invest": False, "loan": None,
    },
    "farmer": {
        "occupation": "farmer", "employment_type": "self_employed",
        "age": (30, 58), "income": (20000, 45000), "volatility": "high",
        "farmer": True, "expense_ratio": (0.6, 0.85),
        "insurance": False, "invest": False, "loan": "agriculture",
    },
    "gig_worker": {
        "occupation": "delivery partner", "employment_type": "gig",
        "age": (21, 35), "income": (22000, 40000), "volatility": "high",
        "gig_worker": True, "expense_ratio": (0.6, 0.85),
        "insurance": False, "invest": False, "loan": None,
    },
    "small_business": {
        "occupation": "shop owner", "employment_type": "self_employed",
        "age": (30, 52), "income": (60000, 130000), "volatility": "high",
        "business_owner": True, "expense_ratio": (0.5, 0.7),
        "insurance": True, "invest": True, "loan": "business",
    },
    "senior_citizen": {
        "occupation": "retired", "employment_type": "retired",
        "age": (61, 78), "income": (30000, 60000), "volatility": "low",
        "expense_ratio": (0.5, 0.7), "insurance": True, "invest": True,
        "loan": None,
    },
    "homemaker_woman": {
        "occupation": "homemaker", "employment_type": "homemaker",
        "age": (28, 45), "income": (0, 20000), "volatility": "low",
        "gender": "female", "expense_ratio": (0.6, 0.85),
        "insurance": False, "invest": False, "loan": None,
    },
    "low_income": {
        "occupation": "daily wage labourer", "employment_type": "informal",
        "age": (24, 50), "income": (8000, 16000), "volatility": "high",
        "expense_ratio": (0.78, 0.96), "insurance": False, "invest": False,
        "loan": None,
    },
    "variable_income": {
        "occupation": "commission sales agent", "employment_type": "self_employed",
        "age": (26, 48), "income": (25000, 85000), "volatility": "high",
        "gig_worker": True, "expense_ratio": (0.5, 0.8),
        "insurance": True, "invest": True, "loan": "personal",
    },
}

_EXPENSE_CATEGORIES = ["rent", "food", "utilities", "transport", "shopping", "healthcare"]
_SYMBOLS = ["NIFTYBEES", "GOLDBEES", "BLUECHIP", "DEBTFUND", "BALANCED"]


def _month_start(months_ago: int) -> date:
    today = date.today().replace(day=1)
    month = today.month - 1 - months_ago
    year = today.year + month // 12
    month = month % 12 + 1
    return date(year, month, 1)


def _income_frequency(volatility: str) -> str:
    return {"low": "regular", "high": "irregular"}.get(volatility, "regular")


def _make_transactions(base_income: float, expense_ratio: float, volatility: str,
                       months: int = 12) -> List[Transaction]:
    txns: List[Transaction] = []
    for m in range(months, 0, -1):
        start = _month_start(m)
        # Income credit (varies for high-volatility personas)
        if base_income > 0:
            factor = random.uniform(0.55, 1.45) if volatility == "high" else random.uniform(0.95, 1.05)
            income = round(base_income * factor, 2)
            txns.append(Transaction(
                transaction_date=start + timedelta(days=random.randint(0, 3)),
                category="salary" if volatility == "low" else "income",
                amount=income, transaction_type="credit",
                description="Monthly income (demo)",
            ))
        # Expense debits across a few categories
        monthly_expense = base_income * expense_ratio if base_income > 0 else random.uniform(6000, 12000)
        n_cats = random.randint(3, len(_EXPENSE_CATEGORIES))
        cats = random.sample(_EXPENSE_CATEGORIES, n_cats)
        weights = [random.random() for _ in cats]
        wsum = sum(weights) or 1.0
        for cat, w in zip(cats, weights):
            amt = round(monthly_expense * (w / wsum), 2)
            if amt <= 0:
                continue
            txns.append(Transaction(
                transaction_date=start + timedelta(days=random.randint(4, 27)),
                category=cat, amount=amt, transaction_type="debit",
                description=f"{cat.title()} (demo)",
            ))
    return txns


def _persona_profile(persona_key: str, spec: dict) -> dict:
    age = random.randint(*spec["age"])
    income_lo, income_hi = spec["income"]
    monthly_income = random.uniform(income_lo, income_hi)
    annual_income = round(monthly_income * 12, 2)
    return {
        "age": age,
        "gender": spec.get("gender") or random.choice(["male", "female"]),
        "occupation": spec["occupation"],
        "occupations": [spec["occupation"]],
        "employment_type": spec["employment_type"],
        "annual_income": annual_income,
        "state": random.choice(_STATES),
        "student_status": spec.get("student_status", False),
        "farmer": spec.get("farmer", False),
        "gig_worker": spec.get("gig_worker", False),
        "business_owner": spec.get("business_owner", False),
        "social_category": random.choice([None, "general", "obc", "sc", "st"]),
        "dependents": random.randint(0, 4),
        "family_size": random.randint(1, 6),
        "persona": persona_key,
        "_monthly_income": round(monthly_income, 2),
    }


def _build_user(db: Session, *, email: str, name: str, role: str,
                persona_key: str, pw_hash: str) -> None:
    spec = PERSONAS[persona_key]
    user = User(email=email, password_hash=pw_hash, full_name=name, role=role)
    db.add(user)
    db.flush()

    pdata = _persona_profile(persona_key, spec)
    monthly_income = pdata.pop("_monthly_income")
    volatility_kind = spec["volatility"]

    # Age range bucket (coarse)
    age = pdata["age"]
    pdata["age_range"] = (
        "18-24" if age < 25 else "25-34" if age < 35 else
        "35-44" if age < 45 else "45-59" if age < 60 else "60+"
    )
    pdata["consent_status"] = True
    db.add(UserProfile(user_id=user.id, **pdata))

    # Grant the standard consents so the (consent-gated) analysis endpoints are
    # reachable for demo logins. Consent is explicit + revocable in the app;
    # here we simulate a user who has opted in on first login.
    for purpose in ("data_processing", "financial_analysis",
                    "scheme_matching", "document_processing"):
        db.add(Consent(user_id=user.id, purpose=purpose, granted=True))

    # Transactions -> derive income stats
    txns = _make_transactions(monthly_income, random.uniform(*spec["expense_ratio"]),
                              volatility_kind)
    for t in txns:
        t.user_id = user.id
        db.add(t)

    incomes = [t.amount for t in txns if t.transaction_type == "credit"]
    expenses = [t.amount for t in txns if t.transaction_type == "debit"]
    stats = finance_tools.income_statistics(incomes)
    avg_expense = round(sum(expenses) / 12, 2) if expenses else 0.0
    emergency = round(avg_expense * random.uniform(0.5, 6.0), 2)
    db.add(FinancialProfile(
        user_id=user.id,
        monthly_income_estimate=stats["mean"],
        monthly_expense_estimate=avg_expense,
        emergency_fund=emergency,
        income_frequency=_income_frequency(volatility_kind),
        income_volatility=stats["volatility"],
        current_balance=round(emergency + random.uniform(-5000, 40000), 2),
    ))

    # Optional loan
    loan_kind = spec.get("loan")
    if loan_kind:
        principal, rate, tenure = {
            "home": (2500000, 8.6, 240),
            "business": (600000, 13.5, 60),
            "agriculture": (150000, 7.0, 36),
            "personal": (300000, 14.0, 48),
        }[loan_kind]
        principal = round(principal * random.uniform(0.7, 1.2), 2)
        emi = finance_tools.calculate_emi(principal, rate, tenure)
        loan = Loan(user_id=user.id, loan_type=loan_kind, principal=principal,
                    interest_rate=rate, tenure_months=tenure, emi=emi,
                    start_date=date.today() - timedelta(days=random.randint(30, 600)),
                    status="active")
        db.add(loan)
        db.flush()
        for i in range(1, 4):  # a few upcoming instalments
            db.add(LoanPayment(loan_id=loan.id,
                               due_date=date.today() + timedelta(days=30 * i),
                               amount=emi, paid=False))

    # Optional investments (paper portfolio)
    if spec.get("invest"):
        pf = Portfolio(user_id=user.id, cash_balance=round(random.uniform(20000, 90000), 2),
                       starting_cash=100000.0)
        db.add(pf)
        db.flush()
        for sym in random.sample(_SYMBOLS, random.randint(1, 3)):
            qty = round(random.uniform(5, 60), 2)
            price = round(random.uniform(80, 320), 2)
            db.add(Holding(portfolio_id=pf.id, symbol=sym, quantity=qty, avg_price=price))
            db.add(Trade(portfolio_id=pf.id, symbol=sym, side="buy", quantity=qty, price=price))
        db.add(InvestmentProfile(
            user_id=user.id,
            risk_preference=random.choice(["low", "moderate", "high"]),
            investment_horizon_years=random.randint(3, 20),
            monthly_capacity=round(monthly_income * random.uniform(0.05, 0.2), 2),
        ))

    # Optional insurance
    if spec.get("insurance"):
        db.add(InsuranceProfile(
            user_id=user.id, policy_type="term_life",
            coverage_amount=round(random.choice([500000, 1000000, 2500000, 5000000]), 2),
            premium=round(random.uniform(4000, 20000), 2),
            provider="DemoLife Insurer",
            renewal_date=date.today() + timedelta(days=random.randint(30, 330)),
        ))


def generate(db: Session, n_random: int = 52, reset: bool = True) -> Dict[str, int]:
    """Populate the database with demo accounts. Returns a small report.

    Defaults to 3 fixed + 52 random = 55 demo users (spec asks for 50+), spread
    across ten personas including low-income and variable-income profiles.
    """
    pw_hash = hash_password(DEMO_PASSWORD)

    if reset:
        # Clear prior demo data (order respects FKs loosely; SQLite is lenient).
        for model in (Trade, Holding, Portfolio, InvestmentProfile, LoanPayment,
                      Loan, Transaction, InsuranceProfile, InsurancePayment,
                      DocumentMetadata, DocumentImport, Document, FinancialProfile,
                      Consent, UserProfile):
            db.execute(delete(model))
        db.execute(delete(User))
        db.commit()

    # Fixed, predictable accounts (spec section 33: freelancer "Demo User").
    fixed = [
        ("demo@omnilife.ai", "Demo User", "user", "freelancer"),
        ("reviewer@omnilife.ai", "Review Officer", "reviewer", "salaried_stable"),
        ("admin@omnilife.ai", "System Admin", "admin", "salaried_stable"),
    ]
    for email, name, role, persona in fixed:
        _build_user(db, email=email, name=name, role=role,
                    persona_key=persona, pw_hash=pw_hash)

    # Random users spread across personas.
    persona_keys = list(PERSONAS.keys())
    for i in range(n_random):
        persona = persona_keys[i % len(persona_keys)]
        if _fake is not None:
            name = _fake.name()
            email = f"user{i+1}." + _fake.user_name()[:12] + "@demo.omnilife.ai"
        else:
            name = f"Demo Person {i+1}"
            email = f"user{i+1}@demo.omnilife.ai"
        _build_user(db, email=email, name=name, role="user",
                    persona_key=persona, pw_hash=pw_hash)

    db.commit()
    total = db.scalar(select(User).where(User.email == "demo@omnilife.ai"))
    return {"fixed_accounts": len(fixed), "random_users": n_random,
            "demo_user_id": total.id if total else None}


def main() -> None:
    init_db()
    with SessionLocal() as db:
        report = generate(db)
    print(f"[demo-data] {report}")
    print(f"[demo-data] Login with any account using password: {DEMO_PASSWORD}")
    print("[demo-data] Try: demo@omnilife.ai / reviewer@omnilife.ai / admin@omnilife.ai")


if __name__ == "__main__":
    main()
