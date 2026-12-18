"""Government scheme agent — retrieval + DETERMINISTIC eligibility.

Two-stage design (spec sections 3, 12, 26):
  1. Retrieval surfaces *candidate* schemes relevant to the user's profile/query.
  2. A deterministic module checks eligibility against structured fields
     (:mod:`app.services.scheme_matching`, shared with the API so every tab and
     the agent can never disagree).

The LLM never decides eligibility and never invents schemes — it may only
explain the deterministic result. Every recommendation cites its source and
states whether the criteria were verified. A scheme is reported as a confident
match only when the rules that CAN be checked all pass; unverifiable conditions
and missing profile data are surfaced instead of being papered over.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import AgentResult, BaseAgent
from app.models.user import UserProfile
from app.rag.retriever import scheme_retriever
from app.services import occupation_map, scheme_matching

# Re-exported for the API and tests (single implementation of the rules).
ELIGIBILITY_POTENTIAL = scheme_matching.ELIGIBILITY_POTENTIAL
ELIGIBILITY_POSSIBLE = scheme_matching.ELIGIBILITY_POSSIBLE
ELIGIBILITY_CONDITIONAL = scheme_matching.ELIGIBILITY_CONDITIONAL
ELIGIBILITY_INSUFFICIENT = scheme_matching.ELIGIBILITY_INSUFFICIENT
ELIGIBILITY_UNLIKELY = scheme_matching.ELIGIBILITY_UNLIKELY


def _iso(value) -> Optional[str]:
    return value.isoformat() if hasattr(value, "isoformat") else value


def profile_to_dict(profile: Optional[UserProfile]) -> Dict[str, object]:
    """The saved profile as the flat dict the matching rules consume."""
    return scheme_matching.profile_snapshot(profile)


def evaluate_eligibility(scheme, profile: Dict[str, object]) -> Dict[str, object]:
    """Deterministically check a profile against a scheme's structured criteria."""
    return scheme_matching.evaluate(scheme, profile)


def classify_eligibility(matched: List[str], unmet: List[str], unknown: List[str]) -> str:
    """Legacy 3-argument wrapper around the shared taxonomy."""
    return scheme_matching.classify(matched, unmet, unknown, [])


class SchemeAgent(BaseAgent):
    name = "scheme"
    domain = "scheme"

    def analyze(self, db: Session, user_id: int, context: dict) -> AgentResult:
        profile_row = db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
        profile = profile_to_dict(profile_row)

        query = (context or {}).get("query") or _profile_query(profile_row)
        filters = {"state": profile["state"]} if profile.get("state") else {}

        candidates = scheme_retriever.retrieve(db, query, top_k=8, filters=filters)
        tools_used = ["scheme_retriever.retrieve", "scheme_matching.evaluate"]
        retrieval = {c["scheme_code"]: c["score"] for c in candidates}

        ranked = scheme_matching.ranked_candidates(db, profile, retrieval)
        evaluated: List[dict] = []
        recommendations: List[dict] = []
        confirmed = 0

        for scheme, rel in ranked:
            elig = scheme_matching.evaluate(scheme, profile)
            signals = occupation_map.match_reasons(scheme.category, scheme.occupation or "", profile)
            evaluated.append({
                "scheme_code": scheme.scheme_code,
                "last_verified": _iso(scheme.last_verified),
                "verification_status": scheme.verification_status,
                "relevance": rel["score"],
                "matched_signals": signals,
                **elig,
            })
            if elig["status"] == scheme_matching.ELIGIBILITY_UNLIKELY:
                continue
            confirmed += elig["status"] == scheme_matching.ELIGIBILITY_POTENTIAL
            recommendations.append(self._recommendation(scheme, elig, rel, signals))

        findings = self._findings(ranked, recommendations, confirmed, profile)
        present = len(profile.get("present_fields") or [])
        confidence, band, review = self._score(
            present_fields=present,
            expected_fields=7,
            triggered=[],
            sources=len(candidates),
            retrieval_relevance=(sum(retrieval.values()) / len(retrieval)) if retrieval else 0.0,
        )
        for rec in recommendations:
            rec["confidence"] = confidence
            rec["requires_human_review"] = review

        return AgentResult(
            agent=self.name,
            status="completed",
            confidence=confidence,
            confidence_band=band,
            requires_human_review=review,
            inputs_used=["user_profile", "scheme_knowledge_base"],
            findings=findings,
            recommendations=recommendations,
            evidence={
                "query": query,
                "candidates": candidates,
                "eligibility_evaluations": evaluated,
                "retrieval_backend": scheme_retriever.backend,
                "profile_fields_used": profile.get("present_fields", []),
                "ranking_note": (
                    "Relevance is a stated weighting of your occupations and enabled toggles — "
                    "it is not a probability of eligibility. Eligibility itself is decided by the "
                    "scheme's own criteria."
                ),
                "disclaimer": (
                    "Eligibility shown is indicative and based on the criteria recorded in this "
                    "knowledge base. Verify on the official source before applying."
                ),
            },
            tools_used=tools_used,
            rag_sources=list(dict.fromkeys(c["source"] for c in candidates)),
            narrative=self._narrate(findings, {"eligible_count": len(recommendations)}),
        )

    def _recommendation(self, scheme, elig: dict, rel: dict, signals: List[str]) -> dict:
        label = {
            scheme_matching.ELIGIBILITY_POTENTIAL: "You may be eligible",
            scheme_matching.ELIGIBILITY_POSSIBLE: "Possibly eligible — more details needed",
            scheme_matching.ELIGIBILITY_CONDITIONAL: "Eligible if the unverified conditions hold",
            scheme_matching.ELIGIBILITY_INSUFFICIENT: "Not enough information yet",
        }.get(elig["status"], "Review eligibility")
        why = []
        if elig["matched"]:
            why.append("Criteria met: " + "; ".join(elig["matched"]))
        if elig["needs_info"]:
            why.append("Add to your profile: " + ", ".join(elig["needs_info"]))
        if elig["unverifiable"]:
            why.append("Verify officially: " + "; ".join(elig["unverifiable"]))
        if signals:
            why.append("Relevant because: " + ", ".join(signals))
        if rel["reasons"]:
            why.append("Ranked high: " + "; ".join(rel["reasons"]))
        return self._rec(
            title=f"{label}: {scheme.scheme_name}",
            description=scheme.benefits or scheme.eligibility_text or "",
            reason=" · ".join(why),
            action=(scheme.application_method or "Verify details on the official source before applying."),
            evidence={
                "scheme_code": scheme.scheme_code,
                "status": elig["status"],
                "matched": elig["matched"],
                "failed": elig["failed"],
                "needs_info": elig["needs_info"],
                "unverifiable": elig["unverifiable"],
                "matched_signals": signals,
                "relevance": rel["score"],
                "official_source": scheme.official_source,
                "application_url": scheme.application_url,
                "verification_status": scheme.verification_status,
                "last_verified": _iso(scheme.last_verified),
                "documents_required": scheme.documents_required,
                "limitations": scheme.limitations,
            },
            severity="info",
            rec_type="scheme_match",
        )

    def _findings(self, ranked, recommendations, confirmed: int, profile: dict) -> List[str]:
        if not ranked:
            return ["The scheme knowledge base has no records relevant to the current profile yet."]
        findings = [
            f"Evaluated {len(ranked)} relevant scheme(s); {len(recommendations)} are worth reviewing "
            f"and {confirmed} meet every criterion we can check."
        ]
        if profile.get("present_fields"):
            findings.append("Profile details used: " + ", ".join(profile["present_fields"]) + ".")
        else:
            findings.append(
                "No eligibility details are saved yet, so most results need more information — "
                "add age, state, income and occupation in your profile."
            )
        unverifiable = {
            cond for rec in recommendations for cond in (rec["evidence"].get("unverifiable") or [])
        }
        if unverifiable:
            findings.append(
                "Conditions this prototype cannot check (verify officially): "
                + "; ".join(sorted(unverifiable)[:4]) + "."
            )
        findings.extend(rec["title"] for rec in recommendations[:5])
        return findings


def _profile_query(profile: Optional[UserProfile]) -> str:
    """Build a retrieval query from profile attributes when none is supplied."""
    snapshot = scheme_matching.profile_snapshot(profile)
    bits = [
        *[str(o) for o in snapshot.get("occupations") or []],
        snapshot.get("employment_type"),
        "student" if snapshot.get("student_status") else "",
        "farmer" if snapshot.get("farmer") else "",
        "gig worker" if snapshot.get("gig_worker") else "",
        "business owner" if snapshot.get("business_owner") else "",
        "disability" if snapshot.get("disability_status") else "",
        "woman" if snapshot.get("gender") == "female" else "",
        snapshot.get("social_category"),
        snapshot.get("state"),
        "pension savings health insurance subsidy",
    ]
    return " ".join(str(b) for b in bits if b) or "government welfare schemes"


scheme_agent = SchemeAgent()
