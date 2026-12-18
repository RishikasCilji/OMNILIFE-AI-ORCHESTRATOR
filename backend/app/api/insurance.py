"""Insurance router: manage (synthetic) policies + protection-gap analysis.

No real insurance is bought or sold — policies are user-entered demo records.
"""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.insurance_agent import insurance_agent
from app.api.deps import require_consent
from app.database import get_db
from app.models.insurance import InsuranceProfile
from app.models.user import User
from app.schemas.insurance import InsuranceProfileIn, InsuranceProfileOut
from app.security.auth import get_current_user
from app.services import audit_service

router = APIRouter(prefix="/insurance", tags=["insurance"])


@router.get("", response_model=List[InsuranceProfileOut])
def list_policies(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return list(
        db.execute(
            select(InsuranceProfile).where(InsuranceProfile.user_id == user.id)
        ).scalars().all()
    )


@router.post("", response_model=InsuranceProfileOut, status_code=201)
def create_policy(
    payload: InsuranceProfileIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policy = InsuranceProfile(user_id=user.id, **payload.model_dump())
    db.add(policy)
    db.commit()
    db.refresh(policy)
    audit_service.log_action(
        db, user_id=user.id, action="insurance.add_policy",
        detail={"policy_type": payload.policy_type},
    )
    db.commit()
    return policy


@router.delete("/{policy_id}", status_code=204)
def delete_policy(
    policy_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    policy = db.get(InsuranceProfile, policy_id)
    if policy is None or policy.user_id != user.id:
        raise HTTPException(404, "Policy not found.")
    db.delete(policy)
    db.commit()


@router.get("/analyze")
def analyze(
    user: User = Depends(require_consent("financial_analysis")),
    db: Session = Depends(get_db),
) -> dict:
    return insurance_agent.run(db, user.id).to_dict()
