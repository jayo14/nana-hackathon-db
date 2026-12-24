"""Every published edition with who entered it, who won and why."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Edition, Hackathon, Location, Prize, Project, Result, Submission, Team
from app.models.enums import ReviewState
from app.services.records import to_dict
from app.services.search import _sources

APPROVED = ReviewState.APPROVED


def _entries(db: Session, edition_id) -> list[dict]:
    rows = db.execute(
        select(Submission, Project, Team)
        .outerjoin(Project, Project.id == Submission.project_id)
        .outerjoin(Team, Team.id == Submission.team_id)
        .where(Submission.edition_id == edition_id, Submission.review_state == APPROVED)
    ).all()
    entries = []
    for submission, project, team in rows:
        results = list(
            db.scalars(
                select(Result).where(
                    Result.submission_id == submission.id, Result.review_state == APPROVED
                )
            )
        )
        views = []
        for result in results:
            prizes = db.scalars(
                select(Prize).where(Prize.result_id == result.id, Prize.review_state == APPROVED)
            )
            views.append({**to_dict(result), "prizes": [to_dict(p) for p in prizes]})
        cited = [("submission", submission), *[("result", r) for r in results]]
        entries.append(
            {
                "project": to_dict(project)
                if project and project.review_state == APPROVED
                else None,
                "team": team.name if team and team.review_state == APPROVED else None,
                "results": views,
                "sources": _sources(db, cited),
            }
        )

    # Winners first, then by name, so a long ranked list reads in order.
    def order(entry):
        ranks = [r["rank"] for r in entry["results"] if r["rank"]]
        name = (entry["project"] or {}).get("name") or entry["team"] or ""
        return (min(ranks, default=10**6), name.lower())

    return sorted(entries, key=order)


def hackathons(
    db: Session,
    *,
    name: str | None = None,
    state: str | None = None,
    year: int | None = None,
    event_format: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict:
    stmt = (
        select(Edition, Hackathon, Location)
        .join(Hackathon, Hackathon.id == Edition.hackathon_id)
        .outerjoin(Location, Location.id == Edition.location_id)
        .where(Edition.review_state == APPROVED, Hackathon.review_state == APPROVED)
    )
    if name:
        stmt = stmt.where(Hackathon.name.icontains(name))
    if state:
        stmt = stmt.where(func.lower(Location.state) == state.lower())
    if year:
        stmt = stmt.where(Edition.year == year)
    if event_format:
        stmt = stmt.where(Edition.event_format == event_format)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(
        stmt.order_by(Edition.year.desc(), Hackathon.name, Edition.label.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        {
            "hackathon": {"id": hackathon.id, "name": hackathon.name},
            "edition": to_dict(edition),
            "state": location.state if location else None,
            "city": location.city if location else None,
            "entries": _entries(db, edition.id),
        }
        for edition, hackathon, location in rows
    ]
    return {"items": items, "meta": {"total": total, "limit": limit, "offset": offset}}
