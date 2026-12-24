"""Publish the loaded reference records, so readers such as Nana can see them.

  python -m app.pilot.publish --reviewer NAME           shows what would be published
  python -m app.pilot.publish --reviewer NAME --apply   publishes it

Run this only after reading data/pilot: it records NAME as the reviewer. It touches only records
made by the reference loader, never anything a model extracted. Each claim gets the highest status
its sources allow, under the same rules as the review API. People are left out unless
--include-people is given.
"""

import argparse
import json
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_sessionmaker
from app.core.errors import RuleViolation
from app.core.security import Principal
from app.models import AuditLog, ReviewTask
from app.models.enums import ReviewState, ReviewTaskKind, Role, TaskStatus
from app.models.enums import VerificationStatus as VS
from app.pilot.loader import ACTOR
from app.services import evidence, records, review

REASON = "Reference set published by its reviewer"
PERSONAL = ("person", "team_membership", "judging_assignment")


def _clear_disputed_counts(db: Session, edition_id, reviewer: Principal) -> None:
    """A number the sources disagree on must not be published as fact. Both claims stay."""
    edition = evidence.get_record(db, "edition", edition_id)
    disputed = len(evidence.live_claims(db, "edition", edition_id, "participant_count")) > 1
    if disputed and edition.participant_count is not None:
        records.update(db, "edition", edition_id, {"participant_count": None}, reviewer, REASON)


def _assess(db: Session, record_type: str, record_id, reviewer: str) -> bool:
    predicate = evidence.PRIMARY_PREDICATE.get(record_type, "exists")
    claims = evidence.live_claims(db, record_type, record_id, predicate)
    for claim in claims:
        for status in (VS.VERIFIED, VS.CORROBORATED, VS.SELF_REPORTED):
            try:
                evidence.set_status(db, claim.id, status, reviewer, REASON)
                return True
            except RuleViolation:
                continue
    return False


def publish(db: Session, reviewer: str, include_people: bool = False) -> dict:
    principal = Principal(reviewer, Role.REVIEWER)
    loaded = db.execute(
        select(AuditLog.subject_type, AuditLog.subject_id).where(
            AuditLog.actor == ACTOR, AuditLog.action == "record.create"
        )
    ).all()
    suspected = set(
        db.scalars(
            select(ReviewTask.subject_id).where(
                ReviewTask.kind == ReviewTaskKind.DUPLICATE, ReviewTask.status == TaskStatus.OPEN
            )
        )
    )
    published: Counter = Counter()
    held: Counter = Counter()
    waiting = []
    for record_type, record_id in loaded:
        record = evidence.get_record(db, record_type, record_id)
        if record.review_state != ReviewState.CANDIDATE:
            continue
        if record_type in PERSONAL and not include_people:
            held["people_not_requested"] += 1
        elif record_id in suspected:
            held["possible_duplicate"] += 1
        else:
            if record_type == "edition":
                _clear_disputed_counts(db, record_id, principal)
            if _assess(db, record_type, record_id, reviewer):
                waiting.append((record_type, record_id))
            else:
                held["evidence_not_enough"] += 1
    # Parents must be published first, so go round until nothing else can be.
    while waiting:
        blocked = []
        for record_type, record_id in waiting:
            try:
                review.decide(db, record_type, record_id, "approve", reviewer, REASON)
                published[record_type] += 1
            except RuleViolation:
                blocked.append((record_type, record_id))
        if len(blocked) == len(waiting):
            held["depends_on_an_unpublished_record"] += len(blocked)
            break
        waiting = blocked
    return {"published": dict(published), "held_back": dict(held)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--include-people", action="store_true")
    args = parser.parse_args()
    with get_sessionmaker()() as db:
        report = publish(db, args.reviewer, args.include_people)
        db.commit() if args.apply else db.rollback()
    print(json.dumps({"applied": args.apply, **report}, indent=1))


if __name__ == "__main__":
    main()
