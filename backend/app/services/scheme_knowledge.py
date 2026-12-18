"""Read access to the government-scheme knowledge base.

Thin query helpers over the ``schemes`` table so the API, the agent and the
matching engine all read the same records with the same filters — one knowledge
base, no per-tab copies.
"""
from __future__ import annotations

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.scheme import Scheme


def all_schemes(db: Session, level: Optional[str] = None, state: Optional[str] = None) -> List[Scheme]:
    stmt = select(Scheme)
    if level:
        stmt = stmt.where(Scheme.scheme_level == level)
    if state:
        stmt = stmt.where(Scheme.state.in_([state, "All India"]))
    return list(db.execute(stmt.order_by(Scheme.scheme_name)).scalars().all())


def for_state(db: Session, state: str) -> List[Scheme]:
    """Schemes specific to ``state`` (never Other States' records)."""
    return list(db.execute(
        select(Scheme).where(Scheme.state == state).order_by(Scheme.scheme_name)
    ).scalars().all())


def by_code(db: Session, scheme_code: str) -> Optional[Scheme]:
    return db.scalar(select(Scheme).where(Scheme.scheme_code == scheme_code))


def filter_schemes(
    db: Session,
    state: Optional[str] = None,
    category: Optional[str] = None,
    beneficiary: Optional[str] = None,
    level: Optional[str] = None,
    q: Optional[str] = None,
) -> List[Scheme]:
    """Browse filters. ``beneficiary`` matches the normalized tags or the free-text
    target group; ``q`` is an all-terms keyword search across the searchable fields.
    """
    stmt = select(Scheme)
    if state:
        stmt = stmt.where(Scheme.state.in_([state, "All India"]))
    if category:
        stmt = stmt.where(Scheme.category == category)
    if level:
        stmt = stmt.where(Scheme.scheme_level == level)
    schemes = list(db.execute(stmt.order_by(Scheme.scheme_name)).scalars().all())

    if beneficiary:
        blob = beneficiary.lower().strip()
        schemes = [
            s for s in schemes
            if blob in {str(t).lower() for t in (s.beneficiary_groups or [])}
            or blob in (s.target_group or "").lower()
            or blob in (s.occupation or "").lower()
        ]
    if q:
        terms = [t for t in q.lower().split() if t]
        schemes = [s for s in schemes if all(t in searchable_text(s) for t in terms)]
    return schemes


def searchable_text(scheme: Scheme) -> str:
    return " ".join(
        str(x or "").lower()
        for x in (
            scheme.scheme_name, scheme.category, scheme.scheme_level, scheme.issuing_authority,
            scheme.target_group, scheme.occupation, scheme.benefits, scheme.eligibility_text,
            scheme.keywords, scheme.official_source, scheme.state,
            " ".join(scheme.beneficiary_groups or []),
        )
    )


def filter_options(db: Session) -> dict:
    """Distinct values for the Browse filters, plus counts for context."""
    schemes = all_schemes(db)
    groups = sorted({
        str(g).strip() for s in schemes for g in (s.beneficiary_groups or []) if str(g).strip()
    })
    return {
        "categories": sorted({s.category for s in schemes if s.category}),
        "states": sorted({s.state for s in schemes if s.state}),
        "beneficiary_groups": groups,
        "levels": sorted({s.scheme_level for s in schemes if s.scheme_level}),
        "total": len(schemes),
        "verification_statuses": sorted({s.verification_status for s in schemes if s.verification_status}),
    }


def coverage_report(db: Session) -> dict:
    """How complete and how verified the knowledge base currently is."""
    schemes = all_schemes(db)
    by_status: dict = {}
    unverified = []
    for s in schemes:
        status = s.verification_status or "unverified"
        by_status[status] = by_status.get(status, 0) + 1
        if status != "verified":
            unverified.append({"scheme_code": s.scheme_code, "status": status,
                               "unverified_fields": s.unverified_fields or []})
    return {
        "total": len(schemes),
        "by_verification_status": by_status,
        "by_level": {
            "central": sum(1 for s in schemes if s.scheme_level == "central"),
            "state": sum(1 for s in schemes if s.scheme_level == "state"),
            "unclassified": sum(1 for s in schemes if not s.scheme_level),
        },
        "by_category": _tally(s.category for s in schemes),
        "by_state": _tally(s.state for s in schemes if s.state != "All India"),
        "missing_application_url": sum(1 for s in schemes if not s.application_url),
        "not_verified": unverified,
    }


def _tally(values) -> dict:
    out: dict = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items()))
