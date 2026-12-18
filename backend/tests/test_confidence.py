"""Confidence scoring.

Confidence must be derived from measurable factors (not LLM self-assessment),
so it is fully deterministic and testable.
"""
from app.utils.confidence import (
    completeness_from_fields,
    compute_confidence,
    confidence_band,
    requires_human_review,
)


def test_confidence_is_bounded():
    assert 0.0 <= compute_confidence() <= 1.0
    assert 0.0 <= compute_confidence(completeness=0, rule_match=0, sources=0) <= 1.0


def test_full_inputs_give_high_confidence():
    score = compute_confidence(completeness=1, rule_match=1, freshness=1, sources=3,
                               retrieval_relevance=1)
    assert score >= 0.95


def test_missing_inputs_lower_confidence():
    high = compute_confidence(completeness=1.0)
    low = compute_confidence(completeness=0.2)
    assert low < high


def test_more_sources_increase_confidence():
    assert compute_confidence(sources=0) < compute_confidence(sources=3)


def test_clamps_out_of_range_inputs():
    # values above 1 / below 0 must not push the score outside [0,1]
    assert compute_confidence(completeness=5, rule_match=5, retrieval_relevance=9) <= 1.0
    assert compute_confidence(completeness=-3, rule_match=-3) >= 0.0


def test_completeness_from_fields():
    assert completeness_from_fields(3, 6) == 0.5
    assert completeness_from_fields(0, 0) == 1.0   # nothing expected -> full
    assert completeness_from_fields(10, 5) == 1.0  # clamped


def test_confidence_band_thresholds():
    assert confidence_band(0.95) == "high"
    assert confidence_band(0.75) == "moderate"
    assert confidence_band(0.40) == "low"


def test_requires_human_review_below_threshold():
    assert requires_human_review(0.60) is True
    assert requires_human_review(0.85) is False
