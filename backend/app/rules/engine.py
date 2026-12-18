"""Rule engine: evaluates configurable rules against a context dict."""
from __future__ import annotations

from typing import Dict, List, Optional

from app.rules.config import RULES, Rule


class RuleEngine:
    def __init__(self, rules: Optional[List[Rule]] = None):
        self.rules = rules if rules is not None else RULES

    def evaluate(
        self, context: Dict, domain: Optional[str] = None
    ) -> List[Dict[str, object]]:
        """Return triggered rules as flat dicts. Safe to call with partial context."""
        triggered: List[Dict[str, object]] = []
        for rule in self.rules:
            if domain and rule["domain"] != domain:
                continue
            try:
                if rule["condition"](context):
                    triggered.append(
                        {
                            "rule_id": rule["id"],
                            "domain": rule["domain"],
                            "severity": rule["severity"],
                            "weight": rule["weight"],
                            "message": rule["message"],
                            "action": rule["action"],
                        }
                    )
            except Exception:
                # A rule must never crash the workflow (graceful failure).
                continue
        return triggered

    def rule_match_strength(self, triggered: List[Dict], domain: str) -> float:
        """Confidence contribution: 1.0 if a clear rule fired, else neutral 0.75."""
        domain_hits = [t for t in triggered if t["domain"] == domain]
        if not domain_hits:
            return 0.75
        return min(1.0, 0.7 + 0.1 * len(domain_hits))


# Shared singleton
rule_engine = RuleEngine()
