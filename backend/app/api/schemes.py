"""Government scheme router: browse, filter, search, eligibility and recommendations.

All three UI tabs read the SAME knowledge base and the SAME deterministic rules:
``Matched for you`` ranks profiles-relevant schemes, ``Eligibility check`` runs
the rules over that same set and shows why each criterion passed or failed, and
``Browse & search`` exposes the whole knowledge base independently of profile
completeness. Eligibility is decided in Python (:mod:`app.services.scheme_matching`)
— the LLM is never consulted and never invents a scheme.
"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.scheme_agent import scheme_agent
from app.api.deps import get_or_create_profile, require_consent
from app.database import get_db
from app.models.user import User
from app.rag.retriever import scheme_retriever
from app.schemas.scheme import (
    EligibilityResponse,
    EligibilityResult,
    SchemeFilters,
    SchemeOut,
    SchemeQuery,
)
from app.security.auth import get_current_user
from app.services import occupation_map, scheme_knowledge, scheme_matching

router = APIRouter(prefix="/schemes", tags=["schemes"])


# --------------------------------------------------------------------------- #
# Shared evaluation core (used by every tab and the agent)
# --------------------------------------------------------------------------- #
def build_results(db: Session, profile) -> dict:
    """Evaluate every relevant scheme for ``profile`` and rank by relevance."""
    snapshot = scheme_matching.profile_snapshot(profile)
    retrieval = {
        c["scheme_code"]: c["score"]
        for c in scheme_retriever.retrieve(db, scheme_agent_query(snapshot), top_k=30)
    }
    rows = scheme_matching.ranked_candidates(db, snapshot, retrieval)
    knowledge_base_size = len(scheme_knowledge.all_schemes(db))

    results: List[EligibilityResult] = []
    counts: dict = {}
    for scheme, rel in rows:
        elig = scheme_matching.evaluate(scheme, snapshot)
        signals = occupation_map.match_reasons(scheme.category, scheme.occupation or "", snapshot)
        counts[elig["status"]] = counts.get(elig["status"], 0) + 1
        results.append(EligibilityResult(
            scheme_code=scheme.scheme_code, scheme_name=scheme.scheme_name, category=scheme.category,
            scheme_level=scheme.scheme_level, issuing_authority=scheme.issuing_authority,
            state=scheme.state, target_group=scheme.target_group,
            eligible=elig["eligible"], status=elig["status"], matched=elig["matched"],
            failed=elig["failed"], unmet=elig["unmet"], needs_info=elig["needs_info"],
            unknown=elig["unknown"], unverifiable=elig["unverifiable"],
            matched_signals=signals, relevance=rel["score"], relevance_reasons=rel["reasons"],
            benefits=scheme.benefits, limitations=scheme.limitations,
            application_method=scheme.application_method, official_source=scheme.official_source,
            application_url=scheme.application_url, verification_status=scheme.verification_status,
            last_verified=scheme.last_verified,
        ))

    results.sort(key=lambda r: (scheme_matching.STATUS_ORDER.get(r.status, 9), -r.relevance, r.scheme_name))
    missing = scheme_matching.missing_profile_fields(
        [r.model_dump() for r in results]
    )
    reason = None
    if not results:
        reason = (
            "The scheme knowledge base is empty. Load it with "
            "`python scripts/ingest_knowledge_base.py`."
            if knowledge_base_size == 0
            else "No scheme records are relevant to the current profile yet."
        )
    elif not snapshot.get("present_fields"):
        reason = "Your profile has no eligibility details yet, so every result needs more information."
    return {
        "results": results,
        "counts": counts,
        "missing_profile_fields": missing,
        "profile_fields_used": snapshot.get("present_fields", []),
        "knowledge_base_size": knowledge_base_size,
        "empty_state_reason": reason,
    }


def scheme_agent_query(snapshot: dict) -> str:
    bits = [
        *[o for o in snapshot.get("occupations") or []],
        snapshot.get("employment_type"),
        "student" if snapshot.get("student_status") else "",
        "farmer" if snapshot.get("farmer") else "",
        "gig worker" if snapshot.get("gig_worker") else "",
        "business owner" if snapshot.get("business_owner") else "",
        "disability" if snapshot.get("disability_status") else "",
        snapshot.get("state"),
        "pension savings health insurance subsidy",
    ]
    return " ".join(str(b) for b in bits if b) or "government welfare schemes"


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@router.get("", response_model=List[SchemeOut])
def list_schemes(
    category: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    beneficiary: Optional[str] = Query(None),
    level: Optional[str] = Query(None, description="central | state"),
    q: Optional[str] = Query(None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return scheme_knowledge.filter_schemes(
        db, state=state, category=category, beneficiary=beneficiary, level=level, q=q
    )


@router.get("/filters", response_model=SchemeFilters)
def scheme_filters(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return SchemeFilters(**scheme_knowledge.filter_options(db))


@router.get("/coverage")
def coverage(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """How complete/verified the knowledge base is (maintenance transparency)."""
    return scheme_knowledge.coverage_report(db)


@router.post("/search")
def search_schemes(
    payload: SchemeQuery,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Candidate schemes ranked by retrieval relevance (no eligibility claim)."""
    profile = get_or_create_profile(db, user.id)
    query = payload.query or scheme_agent_query(scheme_matching.profile_snapshot(profile))
    filters = {"state": profile.state} if profile.state else {}
    candidates = scheme_retriever.retrieve(db, query, top_k=payload.top_k, filters=filters)
    return {"backend": scheme_retriever.backend, "query": query, "candidates": candidates}


@router.get("/match")
def match_schemes(
    user: User = Depends(require_consent("scheme_matching")),
    db: Session = Depends(get_db),
) -> dict:
    """Run the scheme agent (retrieval + deterministic eligibility, explanation only)."""
    return scheme_agent.run(db, user.id).to_dict()


@router.get("/recommendations", response_model=EligibilityResponse)
def recommendations(
    user: User = Depends(require_consent("scheme_matching")),
    db: Session = Depends(get_db),
) -> EligibilityResponse:
    """'Matched for you': profile-relevant schemes, ranked, with their eligibility.

    Ranking (relevance) and eligibility are reported separately — a scheme being
    ranked first never means the user is eligible for it.
    """
    profile = get_or_create_profile(db, user.id)
    data = build_results(db, profile)
    data.pop("empty_state_reason", None)
    # Rank by relevance alone; the eligibility verdict stays in each row's ``status``.
    # Schemes with no relevance reason are left out unless nothing is relevant yet.
    ranked = sorted(data["results"], key=lambda r: (-r.relevance, r.scheme_name))
    results = [r for r in ranked if r.relevance_reasons or r.matched_signals] or ranked
    return EligibilityResponse(
        results=results, evaluated=len(results),
        knowledge_base_size=data["knowledge_base_size"], counts=data["counts"],
        missing_profile_fields=data["missing_profile_fields"],
        profile_fields_used=data["profile_fields_used"],
    )


@router.get("/eligibility", response_model=EligibilityResponse)
def eligibility(
    user: User = Depends(require_consent("scheme_matching")),
    db: Session = Depends(get_db),
) -> EligibilityResponse:
    """'Eligibility check': deterministic rules over the relevant knowledge base.

    An empty result means the knowledge base is genuinely empty or nothing it
    holds is relevant — the response says which.
    """
    profile = get_or_create_profile(db, user.id)
    data = build_results(db, profile)
    return EligibilityResponse(
        results=data["results"], evaluated=len(data["results"]),
        knowledge_base_size=data["knowledge_base_size"], counts=data["counts"],
        missing_profile_fields=data["missing_profile_fields"],
        profile_fields_used=data["profile_fields_used"],
        empty_state_reason=data["empty_state_reason"],
    )


@router.get("/{scheme_code}", response_model=SchemeOut)
def get_scheme(
    scheme_code: str,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    scheme = scheme_knowledge.by_code(db, scheme_code)
    if scheme is None:
        raise HTTPException(404, "Scheme not found.")
    return scheme
