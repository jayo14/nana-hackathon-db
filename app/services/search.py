"""Keyword search over approved projects, returned with citations and gaps."""

import re

from sqlalchemy import func, literal, or_, select
from sqlalchemy.orm import Session

from app.models import (
    Edition,
    Hackathon,
    Location,
    Person,
    Project,
    Result,
    Submission,
    Team,
    TeamMembership,
)
from app.models.enums import PlacementType, ReviewState
from app.schemas.search import SearchRequest
from app.services import evidence
from app.services.records import to_dict

# Words that describe the whole database, so matching on them ranks nothing.
_GENERIC = {
    "hackathon",
    "hackathons",
    "project",
    "projects",
    "winning",
    "winner",
    "winners",
    "nigeria",
    "nigerian",
    "the",
    "and",
    "for",
    "with",
    "that",
}
_RANKS = {"first": 1, "second": 2, "third": 3}
APPROVED = ReviewState.APPROVED


def _terms(query: str) -> list[str]:
    return [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2 and w not in _GENERIC]


def _sources(db: Session, subjects: list[tuple[str, object]]) -> list[dict]:
    found: dict = {}
    for subject_type, record in subjects:
        for claim in evidence.live_claims(db, subject_type, record.id):
            for link, source in evidence.evidence_for(db, claim.id):
                if source.retrieval_status == "removed":
                    continue
                found[source.id] = {
                    "id": source.id,
                    "url": source.url,
                    "title": source.title,
                    "authority": source.authority,
                    "stance": link.stance,
                    "collected_at": source.collected_at,
                }
    return list(found.values())


def _matching_entries(db: Session, project: Project, request: SearchRequest) -> list:
    filters = request.filters
    stmt = (
        select(Submission, Edition, Hackathon, Location)
        .join(Edition, Edition.id == Submission.edition_id)
        .join(Hackathon, Hackathon.id == Edition.hackathon_id)
        .outerjoin(Location, Location.id == Edition.location_id)
        .where(
            Submission.project_id == project.id,
            Submission.review_state == APPROVED,
            Edition.review_state == APPROVED,
            Hackathon.review_state == APPROVED,
        )
    )
    if filters.year_from:
        stmt = stmt.where(Edition.year >= filters.year_from)
    if filters.year_to:
        stmt = stmt.where(Edition.year <= filters.year_to)
    if filters.states:
        stmt = stmt.where(Location.state.in_(filters.states))
    if filters.result_types:
        ranks = [_RANKS[r] for r in filters.result_types]
        stmt = stmt.where(
            select(Result.id)
            .where(
                Result.submission_id == Submission.id,
                Result.review_state == APPROVED,
                Result.placement_type == PlacementType.OVERALL,
                Result.rank.in_(ranks),
            )
            .exists()
        )
    return db.execute(stmt).all()


def search(db: Session, request: SearchRequest) -> dict:
    document = func.to_tsvector(
        "english",
        func.concat_ws(
            " ",
            Project.name,
            Project.summary,
            Project.problem,
            Project.solution,
            Project.target_users,
            func.array_to_string(Project.domains, " "),
            func.array_to_string(Project.technologies, " "),
        ),
    )
    terms = _terms(request.query)
    if terms:
        tsquery = func.to_tsquery("english", " | ".join(terms))
        rank = func.ts_rank(document, tsquery)
        matches = or_(document.op("@@")(tsquery), *[Project.name.icontains(t) for t in terms])
        stmt = select(Project, rank).where(matches).order_by(rank.desc(), Project.name)
    else:
        stmt = select(Project, literal(0.0)).order_by(Project.name)
    stmt = stmt.where(Project.review_state == APPROVED)

    include = set(request.include)
    filtered = any(request.filters.model_dump().values())
    items = []
    for project, relevance in db.execute(stmt):
        entries = _matching_entries(db, project, request)
        if filtered and not entries:
            continue
        items.append(_item(db, project, float(relevance), entries, include))
        if len(items) == request.limit:
            break
    return {"items": items, "meta": {"returned": len(items), "terms": terms}}


def _item(db: Session, project: Project, relevance: float, entries, include: set) -> dict:
    warnings, cited = [], [("project", project)]
    views = []
    for submission, edition, hackathon, location in entries:
        results = list(
            db.scalars(
                select(Result).where(
                    Result.submission_id == submission.id, Result.review_state == APPROVED
                )
            )
        )
        cited += [("submission", submission), *[("result", r) for r in results]]
        view = {
            "edition": {"id": edition.id, "label": edition.label, "year": edition.year},
            "hackathon": {"id": hackathon.id, "name": hackathon.name},
            "state": location.state if location else None,
            "results": [to_dict(r) for r in results],
        }
        if not results:
            warnings.append(f"Outcome unknown for {hackathon.name} {edition.label}")
        team = db.get(Team, submission.team_id) if submission.team_id else None
        if team is None or team.review_state != APPROVED:
            warnings.append(f"Team unknown for {hackathon.name} {edition.label}")
        else:
            if "teams" in include:
                view["team"] = to_dict(team)
            if "people" in include:
                members = db.scalars(
                    select(Person)
                    .join(TeamMembership, TeamMembership.person_id == Person.id)
                    .where(
                        TeamMembership.team_id == team.id,
                        TeamMembership.review_state == APPROVED,
                        Person.review_state == APPROVED,
                    )
                )
                view["people"] = [{"id": p.id, "name": p.name} for p in members]
        views.append(view)
    if not entries:
        warnings.append("No reviewed competition entry is linked to this project")
    if not (project.problem or project.solution or project.summary):
        warnings.append("The project's function is not documented; do not infer it from the name")
    item = {
        "project": to_dict(project),
        "relevance": round(relevance, 4),
        "verification_status": project.verification_status,
        "entries": views,
        "warnings": warnings,
    }
    if "sources" in include:
        item["sources"] = _sources(db, cited)
    return item
