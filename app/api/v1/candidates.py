"""The queue of extracted items awaiting a person.

To accept one, create the records through the normal endpoints using its source_id,
then mark it promoted here.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import Conflict, NotFound
from app.core.security import Principal, require
from app.models import Candidate
from app.models.enums import CandidateState, Role
from app.services import audit
from app.services.records import to_dict

router = APIRouter(prefix="/candidates", tags=["candidates"])


class CandidateDecision(BaseModel):
    state: Literal["promoted", "rejected"]
    note: str = Field(min_length=3)


@router.get("")
def list_candidates(
    state: CandidateState = CandidateState.PENDING,
    kind: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db, scope="function"),
    _: Principal = Depends(require(Role.RESEARCHER)),
) -> dict:
    stmt = select(Candidate).where(Candidate.state == state)
    if kind:
        stmt = stmt.where(Candidate.kind == kind)
    stmt = stmt.order_by(Candidate.created_at, Candidate.id).limit(limit).offset(offset)
    return {"items": [to_dict(c) for c in db.scalars(stmt)]}


@router.post("/{candidate_id}/decision")
def decide(
    candidate_id: uuid.UUID,
    payload: CandidateDecision,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.REVIEWER)),
) -> dict:
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise NotFound(f"No candidate with id {candidate_id}")
    if candidate.state != CandidateState.PENDING:
        raise Conflict(f"That candidate was already {candidate.state}")
    candidate.state = CandidateState(payload.state)
    candidate.note = payload.note
    candidate.decided_by = principal.name
    db.flush()
    audit.record(db, principal.name, f"candidate.{payload.state}", "candidate", candidate.id)
    return to_dict(candidate)
