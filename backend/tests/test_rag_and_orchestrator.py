"""RAG retrieval and the multi-agent orchestrator against the seeded DB.

Uses the keyword retrieval backend (no embeddings, no network) and the
sequential orchestrator fallback (no LangGraph) — both deterministic.
"""
from app.orchestrator.graph import orchestrator
from app.rag.retriever import scheme_retriever


# ------------------------------ retrieval ---------------------------------- #
def test_retrieval_backend_is_keyword():
    assert scheme_retriever.backend == "keyword"


def test_retrieve_returns_ranked_candidates(db_session):
    results = scheme_retriever.retrieve(db_session, "pension for senior citizens", top_k=5)
    assert isinstance(results, list) and len(results) >= 1
    top = results[0]
    for key in ("scheme_code", "scheme_name", "score", "source"):
        assert key in top
    assert 0.0 <= top["score"] <= 1.0
    # ranked descending
    scores = [r["score"] for r in results]
    assert scores == sorted(scores, reverse=True)


def test_retrieve_respects_top_k(db_session):
    results = scheme_retriever.retrieve(db_session, "insurance health student farmer", top_k=3)
    assert len(results) <= 3


def test_retrieve_every_candidate_cites_a_source(db_session):
    results = scheme_retriever.retrieve(db_session, "education scholarship", top_k=5)
    assert all(r["source"] for r in results)


def test_retrieve_surfaces_last_verified(db_session):
    # Retrieval evidence carries the knowledge-base freshness date (or None).
    results = scheme_retriever.retrieve(db_session, "pension savings", top_k=5)
    assert results, "expected at least one candidate"
    assert all("last_verified" in r for r in results)
    # The seeded KB dates schemes, so at least one candidate exposes a value.
    assert any(r["last_verified"] for r in results)


# ---------------------------- orchestrator --------------------------------- #
def test_orchestrator_scheme_query_engages_scheme_agent(db_session, make_user):
    user, _ = make_user()
    result = orchestrator.run(db_session, user.id,
                              query="government pension scheme eligibility", persist=False)
    assert "scheme" in result["intents"]
    assert "scheme" in result["agents"]
    assert result["engine"] in ("sequential", "langgraph")
    assert result["disclaimer"]


def test_orchestrator_full_sweep_runs_without_error(db_session, make_user):
    user, _ = make_user()
    result = orchestrator.run(db_session, user.id, query=None, persist=False)
    assert len(result["agents"]) >= 1
    # every agent result must expose the standardized contract fields
    for agent_name, payload in result["agents"].items():
        assert "status" in payload
        assert "confidence" in payload
        assert 0.0 <= payload["confidence"] <= 1.0


def test_orchestrator_confidence_and_review_flag(db_session, make_user):
    user, _ = make_user()
    result = orchestrator.run(db_session, user.id, query="loan and insurance", persist=False)
    assert 0.0 <= result["overall_confidence"] <= 1.0
    assert isinstance(result["requires_human_review"], bool)
