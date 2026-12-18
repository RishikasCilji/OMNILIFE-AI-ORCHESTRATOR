"""Deterministic scheme-eligibility evaluation.

The LLM never decides eligibility — this pure function does, against structured
fields. Missing data becomes ``unknown`` (never a wrongful rejection).
"""
from types import SimpleNamespace

from app.agents.scheme_agent import classify_eligibility, evaluate_eligibility


def _scheme(**over):
    base = dict(
        minimum_age=None,
        maximum_age=None,
        income_limit=None,
        gender_requirement="all",
        state="All India",
        occupation="all",
    )
    base.update(over)
    return SimpleNamespace(**base)


def test_fully_eligible():
    scheme = _scheme(minimum_age=18, maximum_age=60, income_limit=800000)
    profile = {"age": 30, "annual_income": 500000}
    result = evaluate_eligibility(scheme, profile)
    assert result["eligible"] is True
    assert result["unmet"] == []
    assert any("age" in m for m in result["matched"])


def test_age_out_of_range_is_unmet():
    scheme = _scheme(minimum_age=18, maximum_age=25)
    result = evaluate_eligibility(scheme, {"age": 40})
    assert result["eligible"] is False
    assert any("age" in u for u in result["unmet"])


def test_income_over_limit_is_unmet():
    scheme = _scheme(income_limit=200000)
    result = evaluate_eligibility(scheme, {"annual_income": 500000})
    assert result["eligible"] is False
    assert any("income" in u for u in result["unmet"])


def test_gender_mismatch_is_unmet():
    scheme = _scheme(gender_requirement="female")
    result = evaluate_eligibility(scheme, {"gender": "male"})
    assert result["eligible"] is False


def test_state_mismatch_is_unmet():
    scheme = _scheme(state="Kerala")
    result = evaluate_eligibility(scheme, {"state": "Karnataka"})
    assert result["eligible"] is False


def test_missing_data_becomes_unknown_not_rejection():
    scheme = _scheme(minimum_age=18, maximum_age=60)
    result = evaluate_eligibility(scheme, {})  # no age supplied
    assert "age" in result["unknown"]
    assert result["eligible"] is True  # unknown must never wrongly exclude


def test_occupation_flag_matches_target_group():
    scheme = _scheme(occupation="farmer")
    matched = evaluate_eligibility(scheme, {"farmer": True})
    assert any("target group" in m for m in matched["matched"])
    # No farmer flag & no occupation -> unknown, still eligible.
    unknownish = evaluate_eligibility(scheme, {"farmer": False})
    assert "occupation/target-group" in unknownish["unknown"]
    assert unknownish["eligible"] is True


# --------------------------- 4-bucket taxonomy ----------------------------- #
def test_classify_unmet_is_likely_not_eligible():
    assert classify_eligibility(["age ok"], ["income too high"], []) == "likely_not_eligible"


def test_classify_all_matched_no_unknown_is_potential():
    assert classify_eligibility(["age ok", "state ok"], [], []) == "potentially_eligible"


def test_classify_matched_with_unknown_is_possible():
    assert classify_eligibility(["age ok"], [], ["income"]) == "possibly_eligible"


def test_classify_nothing_confirmed_is_insufficient():
    assert classify_eligibility([], [], ["age", "income"]) == "not_enough_information"


def test_classify_open_scheme_no_criteria_is_potential():
    # A scheme with no criteria at all: nobody can be disqualified.
    assert classify_eligibility([], [], []) == "potentially_eligible"


def test_evaluate_eligibility_carries_status():
    scheme = _scheme(minimum_age=18, maximum_age=60, income_limit=800000)
    result = evaluate_eligibility(scheme, {"age": 30, "annual_income": 500000})
    # All checkable criteria matched, nothing missing.
    assert result["status"] == "potentially_eligible"

    over_income = evaluate_eligibility(scheme, {"age": 30, "annual_income": 900000})
    assert over_income["status"] == "likely_not_eligible"
