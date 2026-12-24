"""Forget a post its author deleted, hid or had suspended, and whatever rested only on it.

The post's text and every quote from it are erased. A record no other source supports is
deleted. One that another source also saw goes back to the queue and is published again from
that source. The bare address stays, so it is known to be gone.
"""

from collections import Counter

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Candidate, Claim, ClaimEvidence, ClaimRevision, Result, ReviewTask, Source
from app.models.enums import CandidateState
from app.services import audit, evidence

ACTOR = "removal"
REMOVED = "removed"


def _delete_unsupported(db: Session, subjects: set[tuple[str, object]]) -> Counter:
    """Delete records left with no other source, children before parents."""
    deleted: Counter = Counter()
    progress = True
    while progress:
        progress = False
        for record_type, record_id in list(subjects):
            claims = list(
                db.scalars(
                    select(Claim.id).where(
                        Claim.subject_type == record_type, Claim.subject_id == record_id
                    )
                )
            )
            other = db.scalar(
                select(ClaimEvidence.id)
                .join(Source, Source.id == ClaimEvidence.source_id)
                .where(ClaimEvidence.claim_id.in_(claims), Source.retrieval_status != REMOVED)
                .limit(1)
            )
            if other or evidence.dependants(db, record_type, record_id):
                continue
            record = evidence.get_record(db, record_type, record_id)
            db.execute(delete(ClaimRevision).where(ClaimRevision.claim_id.in_(claims)))
            db.execute(delete(ClaimEvidence).where(ClaimEvidence.claim_id.in_(claims)))
            db.execute(delete(Claim).where(Claim.id.in_(claims)))
            db.execute(delete(ReviewTask).where(ReviewTask.subject_id == record_id))
            db.delete(record)
            db.flush()
            subjects.discard((record_type, record_id))
            deleted[record_type] += 1
            progress = True
    return deleted


def _forget_candidates(db: Session, source: Source) -> None:
    gone = str(source.id)
    for candidate in db.scalars(select(Candidate)):
        payload = dict(candidate.payload)
        others = [s for s in payload.get("also_seen_in", []) if s != gone]
        if "variants" in payload:
            payload["variants"] = [v for v in payload["variants"] if v.get("source_id") != gone]
        if candidate.source_id == source.id:
            if not others:
                db.delete(candidate)
                continue
            # Another source saw it too: keep the finding, but none of the deleted words.
            candidate.source_id, others = others[0], others[1:]
            payload["evidence_excerpt"] = ""
            payload.pop("win_reason", None)
            candidate.state = CandidateState.PENDING
        if "also_seen_in" in payload:
            payload["also_seen_in"] = others
        candidate.payload = payload
    db.flush()


def remove_source(db: Session, source: Source) -> dict:
    if source.retrieval_status == REMOVED:
        return {}
    text = source.content_text or ""
    cited = list(
        db.execute(
            select(Claim.subject_type, Claim.subject_id)
            .join(ClaimEvidence, ClaimEvidence.claim_id == Claim.id)
            .where(ClaimEvidence.source_id == source.id)
        )
    )
    for link in db.scalars(select(ClaimEvidence).where(ClaimEvidence.source_id == source.id)):
        link.excerpt = None
    source.content_text = source.content_hash = source.excerpt = source.title = None
    source.retrieval_status = REMOVED
    for record_type, record_id in cited:
        if record_type == "result":
            result = db.get(Result, record_id)
            if result.win_reason and result.win_reason in text:
                result.win_reason = None
    db.flush()
    _forget_candidates(db, source)
    deleted = _delete_unsupported(db, {(t, i) for t, i in cited})
    audit.record(db, ACTOR, "source.remove", "source", source.id)
    return dict(deleted)
