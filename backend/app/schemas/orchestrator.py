"""Orchestrator request/response schemas."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class OrchestrateRequest(BaseModel):
    query: Optional[str] = None


class OrchestrateResponse(BaseModel):
    request_id: str
    query: Optional[str] = None
    intents: List[str]
    engine: str
    overall_confidence: float
    requires_human_review: bool
    agents: Dict[str, Any]
    top_recommendations: List[Any]
    disclaimer: str
