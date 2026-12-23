"""Analysis over approved records only."""

import uuid
from collections import Counter, defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Edition,
    JudgingAssignment,
    Person,
    Prize,
    Project,
    Result,
    Submission,
    TeamMembership,
)
from app.models.enums import RANKED_PLACEMENTS, PlacementType, ReviewState
from app.models.enums import VerificationStatus as VS

_STRENGTH = [VS.CONFLICTING, VS.UNVERIFIED, VS.SELF_REPORTED, VS.CORROBORATED, VS.VERIFIED]
APPROVED = ReviewState.APPROVED


def weakest(*statuses: VS) -> VS:
    return min(statuses, key=_STRENGTH.index)


def recurring_winners(
    db: Session, year_from: int | None, year_to: int | None, minimum_wins: int, limit: int
) -> list[dict]:
    """People with first places. Evidence grades and award types are never summed together."""
    stmt = (
        select(Person, Result, TeamMembership, Edition)
        .join(TeamMembership, TeamMembership.person_id == Person.id)
        .join(Submission, Submission.team_id == TeamMembership.team_id)
        .join(Result, Result.submission_id == Submission.id)
        .join(Edition, Edition.id == Submission.edition_id)
        .where(
            Person.review_state == APPROVED,
            TeamMembership.review_state == APPROVED,
            Submission.review_state == APPROVED,
            Result.review_state == APPROVED,
            Edition.review_state == APPROVED,
            Result.rank == 1,
            Result.placement_type.in_(RANKED_PLACEMENTS),
        )
    )
    if year_from:
        stmt = stmt.where(Edition.year >= year_from)
    if year_to:
        stmt = stmt.where(Edition.year <= year_to)

    people: dict[uuid.UUID, dict] = {}
    for person, result, membership, edition in db.execute(stmt):
        entry = people.setdefault(
            person.id,
            {
                "person_id": person.id,
                "name": person.name,
                "overall": Counter(),
                "category": Counter(),
                "competitions": [],
            },
        )
        grade = weakest(result.verification_status, membership.verification_status)
        kind = "overall" if result.placement_type == PlacementType.OVERALL else "category"
        entry[kind][grade] += 1
        entry["competitions"].append(
            {
                "edition_id": edition.id,
                "year": edition.year,
                "result_id": result.id,
                "placement_type": result.placement_type,
                "category": result.category,
                "verification_status": grade,
            }
        )

    items = [
        {
            "person_id": p["person_id"],
            "name": p["name"],
            "verified_wins": p["overall"][VS.VERIFIED],
            "corroborated_wins": p["overall"][VS.CORROBORATED],
            "self_reported_wins": p["overall"][VS.SELF_REPORTED],
            "conflicting_wins": p["overall"][VS.CONFLICTING],
            "category_wins": {s.value: n for s, n in p["category"].items()},
            "competitions": sorted(p["competitions"], key=lambda c: c["year"]),
        }
        for p in people.values()
        if p["overall"][VS.VERIFIED] >= minimum_wins
    ]
    items.sort(key=lambda i: (-i["verified_wins"], i["name"]))
    return items[:limit]


def competition_history(db: Session, hackathon_id: uuid.UUID) -> list[dict]:
    """Edition by edition, with unknowns shown as unknown."""
    editions = db.scalars(
        select(Edition)
        .where(Edition.hackathon_id == hackathon_id, Edition.review_state == APPROVED)
        .order_by(Edition.year, Edition.label)
    )
    history = []
    for edition in editions:
        submissions = list(
            db.execute(
                select(Submission, Project)
                .outerjoin(Project, Project.id == Submission.project_id)
                .where(Submission.edition_id == edition.id, Submission.review_state == APPROVED)
            )
        )
        by_id = {s.id: p for s, p in submissions}
        projects = [p for p in by_id.values() if p]
        results = list(
            db.scalars(
                select(Result).where(
                    Result.submission_id.in_(by_id), Result.review_state == APPROVED
                )
            )
        )
        prizes: dict[str, float] = defaultdict(float)
        for prize in db.scalars(
            select(Prize).where(
                Prize.result_id.in_([r.id for r in results]), Prize.review_state == APPROVED
            )
        ):
            if prize.amount is not None:
                prizes[f"{prize.currency}:{prize.state.value}"] += float(prize.amount)
        judges = db.scalars(
            select(JudgingAssignment.person_id).where(
                JudgingAssignment.edition_id == edition.id,
                JudgingAssignment.review_state == APPROVED,
                JudgingAssignment.role == "judge",
            )
        )
        history.append(
            {
                "edition_id": edition.id,
                "label": edition.label,
                "year": edition.year,
                "theme": edition.theme,
                "winners": [
                    {
                        "project_id": p.id if (p := by_id[r.submission_id]) else None,
                        "project": p.name if p else None,
                        "submission_id": r.submission_id,
                        "placement_type": r.placement_type,
                        "rank": r.rank,
                        "category": r.category,
                        "verification_status": r.verification_status,
                    }
                    for r in results
                    if r.rank is not None
                ],
                "judge_ids": list(judges) or None,
                "prize_totals": dict(prizes) or None,
                "domains": Counter(d for p in projects for d in p.domains),
                "technologies": Counter(t for p in projects for t in p.technologies),
                "entries_found": len(submissions),
                "entries_reported": edition.reported_submission_count,
            }
        )
    return history
