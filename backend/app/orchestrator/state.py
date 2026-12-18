"""Shared orchestrator state.

Defined as a ``TypedDict`` so it is compatible with LangGraph's state model
while remaining a plain dict for the sequential fallback path.
"""
from __future__ import annotations

from typing import Dict, List, Optional, TypedDict


class OrchestratorState(TypedDict, total=False):
    request_id: str
    user_id: int
    query: Optional[str]
    intents: List[str]
    agents_to_run: List[str]
    results: Dict[str, dict]  # agent name -> AgentResult.to_dict()
    errors: Dict[str, str]
