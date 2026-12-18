"""Intent detection.

Maps a free-text query to the agents that should handle it, using transparent
keyword matching (no hidden LLM step). When no intent is detected, a full
multi-agent analysis is run. This is deliberately simple and auditable.
"""
from __future__ import annotations

from typing import Dict, List

# Agent name -> trigger keywords.
_INTENT_KEYWORDS: Dict[str, List[str]] = {
    "banking": [
        "balance", "cashflow", "cash flow", "spend", "spending", "expense",
        "income", "salary", "account", "transaction", "budget", "save", "saving",
    ],
    "lending": [
        "loan", "emi", "borrow", "debt", "repay", "repayment", "interest",
        "credit", "installment", "instalment", "tenure",
    ],
    "investment": [
        "invest", "investment", "sip", "mutual fund", "portfolio", "stock",
        "equity", "return", "wealth", "grow money", "retirement",
    ],
    "insurance": [
        "insurance", "insure", "cover", "coverage", "policy", "premium",
        "term plan", "health cover", "life cover",
    ],
    "scheme": [
        "scheme", "schemes", "government", "govt", "subsidy", "pension",
        "yojana", "benefit", "welfare", "eligible", "eligibility", "grant",
    ],
}

ALL_AGENTS = ["banking", "lending", "investment", "insurance", "scheme"]


def detect_intents(query: str) -> List[str]:
    """Return the ordered list of agents relevant to ``query``.

    Empty/very short queries => full analysis (all agents).
    """
    if not query or len(query.strip()) < 3:
        return list(ALL_AGENTS)
    q = query.lower()
    hits = [
        agent
        for agent, keywords in _INTENT_KEYWORDS.items()
        if any(kw in q for kw in keywords)
    ]
    # Preserve canonical order and de-duplicate.
    ordered = [a for a in ALL_AGENTS if a in hits]
    return ordered or list(ALL_AGENTS)
