"""Uniform create/list/read/edit routes for every record type, plus nested views."""

import uuid

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import NotFound, RuleViolation
from app.core.security import Principal, require
from app.models import (
    RECORD_TYPES,
    Edition,
    EntityIdentifier,
    JudgingAssignment,
    Location,
    Person,
    Prize,
    Project,
    Result,
    Submission,
    Team,
    TeamMembership,
)
from app.models.enums import ReviewState, Role
from app.schemas.records import CREATE_SCHEMAS
from app.services import evidence, records

router = APIRouter()

PATHS = {
    "organization": "organizations",
    "location": "locations",
    "hackathon": "hackathons",
    "edition": "editions",
    "edition_organization": "edition-organizations",
    "challenge_track": "challenge-tracks",
    "person": "people",
    "team": "teams",
    "team_membership": "team-memberships",
    "judging_assignment": "judging-assignments",
    "project": "projects",
    "project_artifact": "project-artifacts",
    "submission": "submissions",
    "result": "results",
    "prize": "prizes",
}
_RESERVED = {"limit", "offset", "q", "review_state", "state"}


class Edit(BaseModel):
    changes: dict
    reason: str = Field(min_length=3)


def visible_state(principal: Principal, requested: ReviewState | None) -> ReviewState:
    if principal.can(Role.RESEARCHER):
        return requested or ReviewState.APPROVED
    return ReviewState.APPROVED


def view(db: Session, record_type: str, record_id: uuid.UUID, principal: Principal):
    record = evidence.get_record(db, record_type, record_id)
    if record.review_state != ReviewState.APPROVED and not principal.can(Role.RESEARCHER):
        if record.review_state != ReviewState.MERGED:
            raise NotFound(f"No {record_type} with id {record_id}")
    return record


def identifiers(db: Session, entity_type: str, entity_id: uuid.UUID) -> list[dict]:
    stmt = select(EntityIdentifier).where(
        EntityIdentifier.entity_type == entity_type, EntityIdentifier.entity_id == entity_id
    )
    return [{"platform": i.platform, "value": i.value, "url": i.url} for i in db.scalars(stmt)]


def approved(db: Session, model, *where) -> list:
    stmt = select(model).where(model.review_state == ReviewState.APPROVED, *where)
    return list(db.scalars(stmt.order_by(model.created_at)))


def page(db: Session, stmt, limit: int, offset: int) -> dict:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    items = db.scalars(stmt.limit(limit).offset(offset))
    return {"items": [records.to_dict(r) for r in items], "meta": {"total": total}}


def _register(record_type: str, path: str) -> None:
    model = RECORD_TYPES[record_type]
    schema = CREATE_SCHEMAS[record_type]

    def create(
        payload: schema,  # type: ignore[valid-type]
        db: Session = Depends(get_db, scope="function"),
        principal: Principal = Depends(require(Role.RESEARCHER)),
    ) -> dict:
        return records.to_dict(records.create(db, record_type, payload, principal.name))

    def list_(
        request: Request,
        q: str | None = Query(None, description="Substring of the name"),
        state: str | None = Query(None, description="Nigerian state (editions, locations)"),
        review_state: ReviewState | None = None,
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        db: Session = Depends(get_db, scope="function"),
        principal: Principal = Depends(require(Role.READER)),
    ) -> dict:
        stmt = select(model).where(model.review_state == visible_state(principal, review_state))
        if q:
            if not hasattr(model, "name"):
                raise RuleViolation(f"{path} have no name to search")
            stmt = stmt.where(model.name.icontains(q, autoescape=True))
        if state:
            if model is Edition:
                stmt = stmt.join(Location, Location.id == Edition.location_id)
                stmt = stmt.where(Location.state == state)
            elif model is Location:
                stmt = stmt.where(Location.state == state)
            else:
                raise RuleViolation("state only filters editions and locations")
        for key, raw in request.query_params.items():
            if key in _RESERVED:
                continue
            column = model.__table__.columns.get(key)
            if column is None:
                raise RuleViolation(f"Unknown filter: {key}")
            try:
                value = TypeAdapter(column.type.python_type).validate_python(raw)
            except (ValidationError, NotImplementedError) as exc:
                raise RuleViolation(f"Cannot filter {key} by {raw!r}") from exc
            stmt = stmt.where(column == value)
        return page(db, stmt.order_by(model.created_at, model.id), limit, offset)

    def read(
        record_id: uuid.UUID,
        request: Request,
        db: Session = Depends(get_db, scope="function"),
        principal: Principal = Depends(require(Role.READER)),
    ):
        record = view(db, record_type, record_id, principal)
        if record.review_state == ReviewState.MERGED:
            target = str(record.merged_into_id)
            return RedirectResponse(request.url.path.replace(str(record_id), target), 308)
        data = records.to_dict(record)
        if record_type in ("person", "organization"):
            data["identifiers"] = identifiers(db, record_type, record_id)
        if record_type == "team":
            data["members"] = [
                records.to_dict(m)
                for m in approved(db, TeamMembership, TeamMembership.team_id == record_id)
            ]
        return data

    def edit(
        record_id: uuid.UUID,
        payload: Edit = Body(...),
        db: Session = Depends(get_db, scope="function"),
        principal: Principal = Depends(require(Role.RESEARCHER)),
    ) -> dict:
        record = records.update(
            db, record_type, record_id, payload.changes, principal, payload.reason
        )
        return records.to_dict(record)

    tags = [path]
    router.add_api_route(
        f"/{path}",
        create,
        methods=["POST"],
        status_code=201,
        tags=tags,
        name=f"create_{record_type}",
    )
    router.add_api_route(f"/{path}", list_, methods=["GET"], tags=tags, name=f"list_{record_type}")
    router.add_api_route(
        f"/{path}/{{record_id}}",
        read,
        methods=["GET"],
        tags=tags,
        name=f"read_{record_type}",
        response_model=None,
    )
    router.add_api_route(
        f"/{path}/{{record_id}}", edit, methods=["PATCH"], tags=tags, name=f"edit_{record_type}"
    )


for _type, _path in PATHS.items():
    _register(_type, _path)


@router.get("/hackathons/{record_id}/editions", tags=["hackathons"])
def hackathon_editions(
    record_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.READER)),
) -> dict:
    view(db, "hackathon", record_id, principal)
    items = approved(db, Edition, Edition.hackathon_id == record_id)
    return {"items": [records.to_dict(e) for e in sorted(items, key=lambda e: e.year)]}


def _project(db: Session, submission: Submission) -> dict | None:
    """None when the team is known but what it built isn't."""
    if not submission.project_id:
        return None
    return records.to_dict(db.get(Project, submission.project_id))


def _submission_view(db: Session, submission: Submission) -> dict:
    results = approved(db, Result, Result.submission_id == submission.id)
    return {
        **records.to_dict(submission),
        "project": _project(db, submission),
        "team": records.to_dict(db.get(Team, submission.team_id)) if submission.team_id else None,
        "results": [
            {
                **records.to_dict(r),
                "prizes": [
                    records.to_dict(p) for p in approved(db, Prize, Prize.result_id == r.id)
                ],
            }
            for r in results
        ],
    }


@router.get("/editions/{record_id}/submissions", tags=["editions"])
def edition_submissions(
    record_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.READER)),
) -> dict:
    edition = view(db, "edition", record_id, principal)
    items = approved(db, Submission, Submission.edition_id == record_id)
    reported = edition.reported_submission_count
    return {
        "items": [_submission_view(db, s) for s in items],
        "coverage": {
            "found": len(items),
            "reported": reported,
            "missing": max(reported - len(items), 0) if reported is not None else None,
            "note": "Listed entries are those found so far, not necessarily all entries.",
        },
    }


@router.get("/editions/{record_id}/judges", tags=["editions"])
def edition_judges(
    record_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.READER)),
) -> dict:
    view(db, "edition", record_id, principal)
    assignments = approved(db, JudgingAssignment, JudgingAssignment.edition_id == record_id)
    return {
        "items": [
            {**records.to_dict(a), "person": records.to_dict(db.get(Person, a.person_id))}
            for a in assignments
        ],
        "known": bool(assignments),
    }


@router.get("/editions/{record_id}/results", tags=["editions"])
def edition_results(
    record_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.READER)),
) -> dict:
    view(db, "edition", record_id, principal)
    stmt = (
        select(Result, Submission)
        .join(Submission, Submission.id == Result.submission_id)
        .where(
            Submission.edition_id == record_id,
            Result.review_state == ReviewState.APPROVED,
        )
        .order_by(Result.placement_type != "overall", Result.category, Result.rank)
    )
    return {
        "items": [
            {
                **records.to_dict(result),
                "project": _project(db, submission),
                "team_id": submission.team_id,
                "prizes": [
                    records.to_dict(p) for p in approved(db, Prize, Prize.result_id == result.id)
                ],
            }
            for result, submission in db.execute(stmt)
        ]
    }


@router.get("/people/{record_id}/history", tags=["people"])
def person_history(
    record_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.READER)),
) -> dict:
    view(db, "person", record_id, principal)
    teams = [m.team_id for m in approved(db, TeamMembership, TeamMembership.person_id == record_id)]
    entries = approved(db, Submission, Submission.team_id.in_(teams))
    judged = approved(db, JudgingAssignment, JudgingAssignment.person_id == record_id)
    return {
        "competed": [
            {
                **_submission_view(db, s),
                "edition": records.to_dict(db.get(Edition, s.edition_id)),
            }
            for s in entries
        ],
        "judged": [records.to_dict(a) for a in judged],
    }
