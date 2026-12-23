"""Sources, claims and their evidence."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import NotFound
from app.core.security import Principal, require
from app.models import Claim, ClaimRevision, Source
from app.models.enums import ReviewState, Role, SourceAuthority, Stance, VerificationStatus
from app.services import audit, evidence
from app.services.records import to_dict

router = APIRouter()


class SourceCreate(BaseModel):
    url: str
    authority: SourceAuthority
    title: str | None = None
    published_at: date | None = None
    excerpt: str | None = Field(None, max_length=2000)
    content_text: str | None = None


class ClaimCreate(BaseModel):
    subject_type: str
    subject_id: uuid.UUID
    predicate: str = Field(min_length=1)
    value: dict
    source_ids: list[uuid.UUID] = Field(min_length=1)
    stance: Stance = Stance.SUPPORTS
    excerpt: str | None = None


class StatusChange(BaseModel):
    status: VerificationStatus
    reason: str | None = None


class Retraction(BaseModel):
    reason: str = Field(min_length=3)


class AuthorityChange(BaseModel):
    authority: SourceAuthority
    reason: str = Field(min_length=3)


def claim_view(db: Session, claim: Claim) -> dict:
    return {
        **to_dict(claim),
        "evidence": [
            {
                "stance": e.stance,
                "excerpt": e.excerpt,
                "source": {k: v for k, v in to_dict(s).items() if k not in ("content_text",)},
            }
            for e, s in evidence.evidence_for(db, claim.id)
        ],
    }


@router.post("/sources", status_code=201, tags=["sources"])
def create_source(
    payload: SourceCreate,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.RESEARCHER)),
) -> dict:
    data = payload.model_dump()
    # "official" is what makes a claim verifiable, so only a reviewer may assert it.
    if data["authority"] == SourceAuthority.OFFICIAL and not principal.can(Role.REVIEWER):
        data["authority"] = SourceAuthority.INDEPENDENT
    source = evidence.add_source(db, data.pop("url"), **data)
    audit.record(db, principal.name, "source.add", "source", source.id)
    return to_dict(source)


@router.get("/sources/{source_id}", tags=["sources"])
def read_source(
    source_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.READER)),
) -> dict:
    source = db.get(Source, source_id)
    if source is None:
        raise NotFound(f"No source with id {source_id}")
    data = to_dict(source)
    if not principal.can(Role.RESEARCHER):
        if not evidence.is_published(db, source_id):
            raise NotFound(f"No source with id {source_id}")
        data.pop("content_text")
    return data


@router.patch("/sources/{source_id}/authority", tags=["sources"])
def change_authority(
    source_id: uuid.UUID,
    payload: AuthorityChange,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.REVIEWER)),
) -> dict:
    source = db.get(Source, source_id)
    if source is None:
        raise NotFound(f"No source with id {source_id}")
    audit.record(
        db,
        principal.name,
        "source.authority",
        "source",
        source.id,
        {"previous": source.authority, "reason": payload.reason},
    )
    source.authority = payload.authority
    db.flush()
    return to_dict(source)


@router.post("/claims", status_code=201, tags=["claims"])
def create_claim(
    payload: ClaimCreate,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.RESEARCHER)),
) -> dict:
    claim = evidence.add_claim(db, actor=principal.name, **payload.model_dump())
    return claim_view(db, claim)


@router.get("/claims", tags=["claims"])
def list_claims(
    subject_type: str,
    subject_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.READER)),
) -> dict:
    record = evidence.get_record(db, subject_type, subject_id)
    if record.review_state != ReviewState.APPROVED and not principal.can(Role.RESEARCHER):
        raise NotFound(f"No {subject_type} with id {subject_id}")
    claims = evidence.live_claims(db, subject_type, subject_id)
    return {"items": [claim_view(db, c) for c in claims]}


@router.get("/claims/{claim_id}/history", tags=["claims"])
def claim_history(
    claim_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    _: Principal = Depends(require(Role.RESEARCHER)),
) -> dict:
    evidence.get_claim(db, claim_id)
    rows = db.query(ClaimRevision).filter_by(claim_id=claim_id).order_by(ClaimRevision.created_at)
    return {"items": [to_dict(r) for r in rows]}


@router.post("/claims/{claim_id}/status", tags=["claims"])
def change_status(
    claim_id: uuid.UUID,
    payload: StatusChange,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.REVIEWER)),
) -> dict:
    claim = evidence.set_status(db, claim_id, payload.status, principal.name, payload.reason)
    return claim_view(db, claim)


@router.post("/claims/{claim_id}/retract", tags=["claims"])
def retract_claim(
    claim_id: uuid.UUID,
    payload: Retraction,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.REVIEWER)),
) -> dict:
    return claim_view(db, evidence.retract(db, claim_id, principal.name, payload.reason))
