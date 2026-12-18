"""Intent detection — transparent keyword routing (no hidden LLM step)."""
from app.orchestrator.intent import ALL_AGENTS, detect_intents


def test_loan_query_routes_to_lending():
    assert detect_intents("Can I afford a personal loan?") == ["lending"]


def test_investment_query_routes_to_investment():
    assert "investment" in detect_intents("How should I invest via SIP?")


def test_scheme_query_routes_to_scheme():
    assert detect_intents("Which government pension yojana am I eligible for?") == ["scheme"]


def test_multi_intent_preserves_canonical_order():
    intents = detect_intents("insurance premium and my loan emi")
    assert intents == ["lending", "insurance"]  # canonical ALL_AGENTS ordering


def test_empty_or_short_query_runs_full_sweep():
    assert detect_intents("") == ALL_AGENTS
    assert detect_intents("ab") == ALL_AGENTS


def test_unrecognised_query_falls_back_to_full_sweep():
    assert detect_intents("qwerty zxcvb nonsense") == ALL_AGENTS


def test_result_is_subset_of_known_agents():
    for q in ["balance and spending", "term insurance cover", "grow my wealth"]:
        assert set(detect_intents(q)).issubset(set(ALL_AGENTS))
