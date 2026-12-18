"""Multi-agent orchestrator.

Runs the relevant specialised agents for a request, aggregates their results,
persists recommendations + a full audit trail, and returns one combined
response. Uses LangGraph when available (explicit agent graph); otherwise a
deterministic sequential runner with identical output.
"""
from __future__ import annotations

import uuid
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.agents.banking_agent import banking_agent
from app.agents.base import AgentResult
from app.agents.insurance_agent import insurance_agent
from app.agents.investment_agent import investment_agent
from app.agents.lending_agent import lending_agent
from app.agents.scheme_agent import scheme_agent
from app.orchestrator.intent import ALL_AGENTS, detect_intents
from app.orchestrator.state import OrchestratorState
from app.services import audit_service, recommendation_service
from app.utils.logging import get_logger

logger = get_logger(__name__)

_AGENTS = {
    "banking": banking_agent,
    "lending": lending_agent,
    "investment": investment_agent,
    "insurance": insurance_agent,
    "scheme": scheme_agent,
}


class Orchestrator:
    def __init__(self) -> None:
        self.engine = self._select_engine()
        logger.info("Orchestrator engine: %s", self.engine)

    def _select_engine(self) -> str:
        try:
            import langgraph  # noqa: F401,WPS433

            return "langgraph"
        except Exception:  # noqa: BLE001
            return "sequential"

    # ---- public API --------------------------------------------------------
    def run(
        self,
        db: Session,
        user_id: int,
        query: Optional[str] = None,
        persist: bool = True,
    ) -> Dict[str, object]:
        request_id = uuid.uuid4().hex[:12]
        intents = detect_intents(query or "")
        state: OrchestratorState = {
            "request_id": request_id,
            "user_id": user_id,
            "query": query,
            "intents": intents,
            "agents_to_run": intents,
            "results": {},
            "errors": {},
        }

        if self.engine == "langgraph":
            results = self._run_langgraph(db, state)
        else:
            results = self._run_sequential(db, state)

        if persist:
            self._persist(db, request_id, user_id, query, results)

        return self._aggregate(request_id, query, intents, results)

    # ---- runners -----------------------------------------------------------
    def _run_sequential(self, db: Session, state: OrchestratorState) -> Dict[str, dict]:
        results: Dict[str, dict] = {}
        ctx = {"query": state.get("query")}
        for name in state["agents_to_run"]:
            agent = _AGENTS.get(name)
            if agent is None:
                continue
            results[name] = agent.run(db, state["user_id"], ctx).to_dict()
        return results

    def _run_langgraph(self, db: Session, state: OrchestratorState) -> Dict[str, dict]:
        try:
            from langgraph.graph import END, START, StateGraph

            ctx = {"query": state.get("query")}
            to_run = [n for n in state["agents_to_run"] if n in _AGENTS]
            if not to_run:
                return {}

            graph = StateGraph(OrchestratorState)

            def make_node(agent_name: str):
                agent = _AGENTS[agent_name]

                def _node(s: OrchestratorState) -> dict:
                    merged = dict(s.get("results", {}))
                    merged[agent_name] = agent.run(db, s["user_id"], ctx).to_dict()
                    return {"results": merged}

                return _node

            for name in to_run:
                graph.add_node(name, make_node(name))
            # Chain sequentially: START -> a1 -> a2 -> ... -> END
            graph.add_edge(START, to_run[0])
            for prev, nxt in zip(to_run, to_run[1:]):
                graph.add_edge(prev, nxt)
            graph.add_edge(to_run[-1], END)

            compiled = graph.compile()
            final = compiled.invoke(state)
            return final.get("results", {})
        except Exception as exc:  # noqa: BLE001 - fall back to sequential
            logger.warning("LangGraph run failed (%s); using sequential.", type(exc).__name__)
            return self._run_sequential(db, state)

    # ---- persistence + aggregation ----------------------------------------
    def _persist(
        self,
        db: Session,
        request_id: str,
        user_id: int,
        query: Optional[str],
        results: Dict[str, dict],
    ) -> None:
        for name, res in results.items():
            audit_service.log_agent_run(
                db,
                request_id=request_id,
                user_id=user_id,
                agent_name=name,
                input_summary=(query or "full analysis")[:200],
                tools_used=res.get("tools_used", []),
                rag_sources=res.get("rag_sources", []),
                decision=f"{len(res.get('recommendations', []))} recommendation(s)",
                confidence=res.get("confidence", 0.0),
                execution_time_ms=res.get("execution_time_ms", 0),
                status=res.get("status", "completed"),
            )
            recs = res.get("recommendations", [])
            if recs:
                recommendation_service.save_recommendations(db, user_id, name, recs)
            # Alert-level findings become notifications.
            for rec in recs:
                if rec.get("severity") == "alert":
                    audit_service.create_notification(
                        db,
                        user_id=user_id,
                        title=rec.get("title", "Attention needed"),
                        message=rec.get("action", ""),
                        level="alert",
                        category=name,
                    )
        db.commit()

    def _aggregate(
        self,
        request_id: str,
        query: Optional[str],
        intents: List[str],
        results: Dict[str, dict],
    ) -> Dict[str, object]:
        all_recs: List[dict] = []
        confidences: List[float] = []
        needs_review = False
        for res in results.values():
            all_recs.extend(res.get("recommendations", []))
            if res.get("status") == "completed":
                confidences.append(res.get("confidence", 0.0))
            needs_review = needs_review or res.get("requires_human_review", False)

        overall = round(sum(confidences) / len(confidences), 3) if confidences else 0.0
        # Rank recommendations: alerts first, then by confidence.
        severity_rank = {"alert": 0, "warning": 1, "info": 2}
        all_recs.sort(
            key=lambda r: (severity_rank.get(r.get("severity", "info"), 3), -r.get("confidence", 0))
        )

        return {
            "request_id": request_id,
            "query": query,
            "intents": intents,
            "engine": self.engine,
            "overall_confidence": overall,
            "requires_human_review": needs_review,
            "agents": results,
            "top_recommendations": all_recs[:10],
            "disclaimer": (
                "OMNILIFE is an educational prototype. All outputs are general "
                "information for demonstration only — not financial, legal, "
                "investment, tax, or insurance advice. No real accounts or "
                "transactions are involved."
            ),
        }


orchestrator = Orchestrator()
