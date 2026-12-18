"""User profile, financial profile, and consent schemas."""
from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class UserProfileIn(BaseModel):
    """All fields optional so the profile can be built up incrementally."""

    age: Optional[int] = Field(default=None, ge=0, le=120)
    gender: Optional[str] = None
    occupation: Optional[str] = None
    occupations: Optional[List[str]] = None
    employment_type: Optional[str] = None
    income_range: Optional[str] = None
    annual_income: Optional[float] = Field(default=None, ge=0)
    state: Optional[str] = None
    education_status: Optional[str] = None
    family_size: Optional[int] = Field(default=None, ge=0)
    dependents: Optional[int] = Field(default=None, ge=0)
    student_status: Optional[bool] = None
    disability_status: Optional[bool] = None
    business_owner: Optional[bool] = None
    farmer: Optional[bool] = None
    gig_worker: Optional[bool] = None
    social_category: Optional[str] = None
    persona: Optional[str] = None


class UserProfileOut(ORMModel):
    id: int
    user_id: int
    age: Optional[int] = None
    age_range: Optional[str] = None
    gender: Optional[str] = None
    occupation: Optional[str] = None
    occupations: Optional[List[str]] = None
    employment_type: Optional[str] = None
    income_range: Optional[str] = None
    annual_income: Optional[float] = None
    state: Optional[str] = None
    education_status: Optional[str] = None
    family_size: Optional[int] = None
    dependents: Optional[int] = None
    student_status: bool = False
    disability_status: bool = False
    business_owner: bool = False
    farmer: bool = False
    gig_worker: bool = False
    social_category: Optional[str] = None
    persona: Optional[str] = None
    consent_status: bool = False
    # Provenance per attribute: {"state": {"source": "user"}} or
    # {"age": {"source": "document", "document_id": 4, "basis": "...", "estimate": false}}.
    field_sources: Optional[Dict[str, dict]] = None


class FinancialProfileIn(BaseModel):
    monthly_income_estimate: Optional[float] = Field(default=None, ge=0)
    monthly_expense_estimate: Optional[float] = Field(default=None, ge=0)
    emergency_fund: Optional[float] = Field(default=None, ge=0)
    income_frequency: Optional[str] = None
    current_balance: Optional[float] = Field(default=None, ge=0)


class FinancialProfileOut(ORMModel):
    id: int
    user_id: int
    monthly_income_estimate: float
    monthly_expense_estimate: float
    emergency_fund: float
    income_frequency: str
    income_volatility: float
    current_balance: float


class ConsentIn(BaseModel):
    purpose: str
    granted: bool


class ConsentOut(ORMModel):
    id: int
    user_id: int
    purpose: str
    granted: bool
