"""Government scheme schemas."""
from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional

from pydantic import BaseModel

from app.schemas.common import ORMModel


class SchemeOut(ORMModel):
    id: int
    scheme_code: str
    scheme_name: str
    category: str
    scheme_level: Optional[str] = None
    issuing_authority: Optional[str] = None
    state: str
    target_group: Optional[str] = None
    beneficiary_groups: Optional[List[str]] = None
    minimum_age: Optional[int] = None
    maximum_age: Optional[int] = None
    income_limit: Optional[float] = None
    income_limit_basis: Optional[str] = None
    occupation: Optional[str] = None
    education_requirement: Optional[str] = None
    gender_requirement: Optional[str] = None
    social_categories: Optional[List[str]] = None
    conditions_to_verify: Optional[List[str]] = None
    eligibility_text: Optional[str] = None
    benefits: Optional[str] = None
    limitations: Optional[str] = None
    documents_required: Optional[List[str]] = None
    application_method: Optional[str] = None
    official_source: Optional[str] = None
    application_url: Optional[str] = None
    source_urls: Optional[List[str]] = None
    verification_status: Optional[str] = None
    unverified_fields: Optional[List[str]] = None
    last_verified: Optional[date] = None
    last_reviewed: Optional[date] = None


class SchemeQuery(BaseModel):
    query: Optional[str] = None
    top_k: int = 8


class EligibilityResult(BaseModel):
    """One scheme's deterministic eligibility result for the saved profile."""

    scheme_code: str
    scheme_name: str
    category: Optional[str] = None
    scheme_level: Optional[str] = None
    issuing_authority: Optional[str] = None
    state: Optional[str] = None
    target_group: Optional[str] = None
    eligible: bool
    # potentially_eligible | possibly_eligible | eligible_if_verified |
    # not_enough_information | likely_not_eligible
    status: str = "not_enough_information"
    matched: List[str] = []
    failed: List[str] = []
    unmet: List[str] = []                 # legacy alias of ``failed``
    needs_info: List[str] = []            # profile fields the user can supply
    unknown: List[str] = []               # legacy alias of ``needs_info``
    unverifiable: List[str] = []          # conditions only official verification can settle
    matched_signals: List[str] = []       # which occupation/toggle made it relevant
    relevance: float = 0.0                # stated ranking weight, NOT a probability
    relevance_reasons: List[str] = []
    benefits: Optional[str] = None
    limitations: Optional[str] = None
    application_method: Optional[str] = None
    official_source: Optional[str] = None
    application_url: Optional[str] = None
    verification_status: Optional[str] = None
    last_verified: Optional[date] = None


class EligibilityResponse(BaseModel):
    results: List[EligibilityResult] = []
    evaluated: int = 0
    knowledge_base_size: int = 0
    counts: Dict[str, int] = {}
    missing_profile_fields: List[str] = []
    profile_fields_used: List[str] = []
    empty_state_reason: Optional[str] = None


class SchemeFilters(BaseModel):
    categories: List[str] = []
    states: List[str] = []
    beneficiary_groups: List[str] = []
    levels: List[str] = []
    total: int = 0
    verification_statuses: List[str] = []
