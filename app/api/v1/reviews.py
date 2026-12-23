"""Human review: decisions, the task queue, identifiers and merges."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import Principal, require
from app.models.enums import ReviewState, ReviewTaskKind, Role
from app.services import evidence, resolution, review
from app.services.records import to_dict

router = APIRouter()


class Decision(BaseModel):
    decision: Literal["approve", "reject", "unresolved", "request_evidence"]
    reason: str = Field(min_length=3)


class Resolution(BaseModel):
    resolution: str = Field(min_length=3)


class IdentifierCreate(BaseModel):
    entity_type: Literal["person", "organization"]
    entity_id: uuid.UUID
    platform: str
    value: str
    source_id: uuid.UUID


class MergeRequest(BaseModel):
    record_type: str
    source_id: uuid.UUID
    target_id: uuid.UUID
    reason: str = Field(min_length=3)


@router.post("/reviews/records/{record_type}/{record_id}", tags=["review"])
def decide(
    record_type: str,
    record_id: uuid.UUID,
    payload: Decision,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.REVIEWER)),
) -> dict:
    record = review.decide(
        db, record_type, record_id, payload.decision, principal.name, payload.reason
    )
    return to_dict(record)


@router.get("/reviews/tasks", tags=["review"])
def tasks(
    kind: ReviewTaskKind | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db, scope="function"),
    _: Principal = Depends(require(Role.RESEARCHER)),
) -> dict:
    return {"items": [to_dict(t) for t in review.open_tasks(db, kind, limit)]}


@router.post("/reviews/tasks/{task_id}/resolve", tags=["review"])
def resolve(
    task_id: uuid.UUID,
    payload: Resolution,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.REVIEWER)),
) -> dict:
    return to_dict(review.resolve_task(db, task_id, payload.resolution, principal.name))


@router.post("/identifiers", status_code=201, tags=["identity"], response_model=None)
def add_identifier(
    payload: IdentifierCreate,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.RESEARCHER)),
):
    # Identifiers show as soon as the record does, so published records need a reviewer.
    record = evidence.get_record(db, payload.entity_type, payload.entity_id)
    if record.review_state == ReviewState.APPROVED and not principal.can(Role.REVIEWER):
        raise HTTPException(403, "Only a reviewer can add identifiers to a published record")
    identifier, task = resolution.add_identifier(db, actor=principal.name, **payload.model_dump())
    if task:
        # Returned, not raised, so the review task is committed.
        return JSONResponse(
            {
                "detail": "Another record has this identifier; opened a duplicate review",
                "review_task_id": str(task.id),
            },
            status_code=409,
        )
    return to_dict(identifier)


@router.post("/merges", status_code=201, tags=["identity"])
def merge(
    payload: MergeRequest,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.REVIEWER)),
) -> dict:
    return to_dict(resolution.merge(db, actor=principal.name, **payload.model_dump()))


@router.post("/merges/{merge_id}/revert", tags=["identity"])
def unmerge(
    merge_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.REVIEWER)),
) -> dict:
    return to_dict(resolution.unmerge(db, merge_id, principal.name))
