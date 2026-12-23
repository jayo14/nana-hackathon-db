"""Coverage reported field by field, so missing judges can't hide behind a single score."""

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.models import (
    Candidate,
    Claim,
    Edition,
    JudgingAssignment,
    Location,
    Result,
    ReviewTask,
    Submission,
)
from app.models.enums import CandidateState, ReviewState, ReviewTaskKind, TaskStatus
from app.models.enums import VerificationStatus as VS

APPROVED = ReviewState.APPROVED


def coverage(db: Session) -> dict:
    has_judges = exists().where(
        JudgingAssignment.edition_id == Edition.id, JudgingAssignment.review_state == APPROVED
    )
    entries = (
        select(func.count())
        .where(Submission.edition_id == Edition.id, Submission.review_state == APPROVED)
        .correlate(Edition)
        .scalar_subquery()
    )
    has_results = exists().where(
        Result.submission_id == Submission.id,
        Submission.edition_id == Edition.id,
        Submission.review_state == APPROVED,
        Result.review_state == APPROVED,
    )
    rows = db.execute(
        select(Edition, Location.state, has_judges, has_results, entries)
        .outerjoin(Location, Location.id == Edition.location_id)
        .where(Edition.review_state == APPROVED)
    )
    groups: dict[tuple, dict] = {}
    for edition, state, judged, resulted, found in rows:
        g = groups.setdefault(
            (edition.year, state),
            {
                "year": edition.year,
                "state": state,
                "editions": 0,
                "with_dates": 0,
                "with_judges": 0,
                "with_results": 0,
                "entries_found": 0,
                "editions_reporting_entry_count": 0,
                "entries_reported": 0,
                "entries_found_where_reported": 0,
            },
        )
        g["editions"] += 1
        g["with_dates"] += edition.start_date is not None
        g["with_judges"] += judged
        g["with_results"] += resulted
        g["entries_found"] += found
        if edition.reported_submission_count is not None:
            g["editions_reporting_entry_count"] += 1
            g["entries_reported"] += edition.reported_submission_count
            g["entries_found_where_reported"] += found

    def count(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where))

    placements = dict(
        db.execute(
            select(Result.verification_status, func.count())
            .where(Result.review_state == APPROVED)
            .group_by(Result.verification_status)
        ).all()
    )
    return {
        "editions": sorted(groups.values(), key=lambda g: (g["year"], g["state"] or "")),
        "placements_by_status": placements,
        "conflicting_claims": count(
            Claim, Claim.status == VS.CONFLICTING, Claim.retracted.is_(False)
        ),
        "open_duplicate_reviews": count(
            ReviewTask,
            ReviewTask.kind == ReviewTaskKind.DUPLICATE,
            ReviewTask.status == TaskStatus.OPEN,
        ),
        "pending_candidates": count(Candidate, Candidate.state == CandidateState.PENDING),
        "note": "Counts cover what has been found and approved, not everything that happened.",
    }
