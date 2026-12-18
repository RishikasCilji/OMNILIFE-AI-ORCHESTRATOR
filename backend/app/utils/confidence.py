"""Confidence scoring.

Confidence is derived from *measurable* factors (not LLM self-assessment):
completeness of inputs, rule-match strength, data freshness, number of
supporting sources, and retrieval relevance. This keeps the number defensible.
"""
from __future__ import annotations

from typing import Optional

from app.config import settings

# Relative weights for each measurable factor.
_WEIGHTS = {
    "completeness": 0.35,
    "rule_match": 0.30,
    "freshness": 0.10,
    "sources": 0.10,
    "retrieval_relevance": 0.15,
}


def compute_confidence(
    completeness: float = 1.0,
    rule_match: float = 1.0,
    freshness: float = 1.0,
    sources: int = 0,
    retrieval_relevance: Optional[float] = None,
) -> float:
    """Combine measurable factors into a 0..1 confidence score.

    Any factor left at its default contributes neutrally. ``sources`` is mapped
    to 0..1 (0 sources -> 0.4 baseline, 3+ sources -> 1.0).
    """
    source_score = min(1.0, 0.4 + 0.2 * max(sources, 0))
    factors = {
        "completeness": _clamp(completeness),
        "rule_match": _clamp(rule_match),
        "freshness": _clamp(freshness),
        "sources": source_score,
        "retrieval_relevance": _clamp(
            retrieval_relevance if retrieval_relevance is not None else 0.75
        ),
    }
    total_weight = sum(_WEIGHTS.values())
    score = sum(_WEIGHTS[k] * v for k, v in factors.items()) / total_weight
    return round(_clamp(score), 3)


def completeness_from_fields(present: int, expected: int) -> float:
    if expected <= 0:
        return 1.0
    return _clamp(present / expected)


def confidence_band(score: float) -> str:
    if score >= settings.CONFIDENCE_HIGH:
        return "high"
    if score >= settings.CONFIDENCE_MODERATE:
        return "moderate"
    return "low"


def requires_human_review(score: float) -> bool:
    return score < settings.HUMAN_REVIEW_THRESHOLD


def _clamp(x: float) -> float:
    try:
        return max(0.0, min(1.0, float(x)))
    except (TypeError, ValueError):
        return 0.0
