"""Orchestrator router: the single multi-agent entry point.

POST a natural-language query (or nothing for a full sweep) and the
orchestrator runs the relevant specialised agents, aggregates their
deterministic findings, and returns one combined, evidence-aware response.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_consent
from app.database import get_db
from app.models.user import User
from app.orchestrator.graph import orchestrator
from app.schemas.orchestrator import OrchestrateRequest, OrchestrateResponse

router = APIRouter(prefix="/orchestrate", tags=["orchestrator"])


@router.post("", response_model=OrchestrateResponse)
def orchestrate(
    payload: OrchestrateRequest,
    user: User = Depends(require_consent("data_processing")),
    db: Session = Depends(get_db),
) -> OrchestrateResponse:
    result = orchestrator.run(db, user.id, query=payload.query, persist=True)
    return OrchestrateResponse(**result)
