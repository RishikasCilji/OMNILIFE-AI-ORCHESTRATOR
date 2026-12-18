"""Base agent + standardised result contract."""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.rules.engine import rule_engine
from app.services.llm_service import llm_service
from app.utils.confidence import (
    completeness_from_fields,
    compute_confidence,
    confidence_band,
    requires_human_review,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class AgentResult:
    """The single contract every agent returns.

    This is intentionally serialisable (``to_dict``) so it can flow through the
    orchestrator, the API, and the audit trail without transformation.
    """

    agent: str
    status: str = "completed"  # completed | insufficient_data | error
    confidence: float = 0.0
    confidence_band: str = "low"
    inputs_used: List[str] = field(default_factory=list)
    findings: List[str] = field(default_factory=list)
    recommendations: List[dict] = field(default_factory=list)
    evidence: Dict[str, object] = field(default_factory=dict)
    requires_human_review: bool = False
    tools_used: List[str] = field(default_factory=list)
    rag_sources: List[str] = field(default_factory=list)
    narrative: str = ""
    execution_time_ms: int = 0
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict:
        return asdict(self)


class BaseAgent:
    """Base class for all specialised agents.

    Subclasses implement :meth:`analyze`; :meth:`run` wraps it with timing,
    confidence scoring, optional LLM narration, and error isolation.
    """

    name: str = "base"
    domain: str = "general"

    # ---- to be implemented by subclasses ----------------------------------
    def analyze(self, db: Session, user_id: int, context: dict) -> AgentResult:  # noqa: D401
        raise NotImplementedError

    # ---- orchestration wrapper --------------------------------------------
    def run(self, db: Session, user_id: int, context: Optional[dict] = None) -> AgentResult:
        started = time.perf_counter()
        try:
            result = self.analyze(db, user_id, context or {})
        except Exception as exc:  # noqa: BLE001 - one agent must not crash others
            logger.exception("Agent '%s' failed: %s", self.name, type(exc).__name__)
            result = AgentResult(
                agent=self.name,
                status="error",
                findings=["This analysis could not be completed. Other results are unaffected."],
                requires_human_review=True,
            )
        result.execution_time_ms = int((time.perf_counter() - started) * 1000)
        return result

    # ---- helpers for subclasses -------------------------------------------
    def _score(
        self,
        present_fields: int,
        expected_fields: int,
        triggered: List[dict],
        sources: int = 0,
        retrieval_relevance: Optional[float] = None,
        freshness: float = 1.0,
    ) -> tuple:
        """Compute (confidence, band, requires_review) from measurable factors."""
        completeness = completeness_from_fields(present_fields, expected_fields)
        rule_match = rule_engine.rule_match_strength(triggered, self.domain)
        score = compute_confidence(
            completeness=completeness,
            rule_match=rule_match,
            freshness=freshness,
            sources=sources,
            retrieval_relevance=retrieval_relevance,
        )
        return score, confidence_band(score), requires_human_review(score)

    def _narrate(self, findings: List[str], facts: Optional[dict] = None) -> str:
        """Optionally reword findings via the LLM; empty string if unavailable."""
        try:
            return llm_service.explain_findings(self.name, findings, facts)
        except Exception:  # noqa: BLE001
            return ""

    @staticmethod
    def _rec(
        title: str,
        description: str,
        *,
        reason: str = "",
        action: str = "",
        evidence: Optional[dict] = None,
        confidence: float = 0.0,
        severity: str = "info",
        requires_human_review: bool = False,
        rec_type: str = "insight",
    ) -> dict:
        """Build a recommendation dict matching the persistence schema."""
        return {
            "type": rec_type,
            "title": title,
            "description": description,
            "reason": reason,
            "action": action,
            "evidence": evidence or {},
            "confidence": round(confidence, 4),
            "severity": severity,
            "requires_human_review": requires_human_review,
        }
