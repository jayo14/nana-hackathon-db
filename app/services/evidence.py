"""Sources, claims and the rules deciding how well a claim is supported."""

import hashlib
import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFound, RuleViolation
from app.discovery.urls import canonical_url, is_restricted, platform_of, publisher_domain
from app.models import (
    RECORD_TYPES,
    Claim,
    ClaimEvidence,
    ClaimRevision,
    Record,
    ReviewTask,
    Source,
)
from app.models.enums import (
    PlacementType,
    ReviewState,
    ReviewTaskKind,
    SourceAuthority,
    Stance,
    TaskStatus,
)
from app.models.enums import VerificationStatus as VS
from app.services import audit

# The claim that decides a record's own verification status.
PRIMARY_PREDICATE = {"result": "placement", "prize": "prize"}
# Predicates that can only have one true value, so two values are a conflict.
SINGLE_VALUED = {
    "placement",
    "prize",
    "start_date",
    "end_date",
    "city",
    "state",
    "venue",
    "submission_count",
    "participant_count",
    "team_count",
    "prize_pool",
    "winner_name",
    "event_name",
    "first_edition",
    "spelling",
}
_SUPPORTED = {VS.VERIFIED, VS.CORROBORATED, VS.SELF_REPORTED}


class PlacementValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    placement_type: PlacementType
    rank: int | None = None
    category: str | None = None


class PrizeValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Decimal | None = None
    currency: str | None = None
    kind: str = "cash"
    description: str | None = None


def _normalise_value(predicate: str, value: dict) -> dict:
    """Give equal facts equal JSON, so restating a fact never looks like a conflict."""
    try:
        if predicate == "placement":
            return PlacementValue(**value).model_dump(mode="json")
        if predicate == "prize":
            data = PrizeValue(**value)
            if data.amount is not None:
                data.amount = data.amount.quantize(Decimal("0.01"))
            return data.model_dump(mode="json")
        if predicate in ("start_date", "end_date"):
            return {"date": TypeAdapter(date).validate_python(value.get("date")).isoformat()}
    except ValidationError as exc:
        raise RuleViolation(f"Invalid value for {predicate}: {exc.errors()[0]['msg']}") from exc
    return value


def _hash(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


# Self-publishing hosts: a page there is one person's account, not independent reporting.
_PERSONAL_HOSTS = {"medium.com", "substack.com", "dev.to", "hashnode.dev", "blogspot.com"}


def retrieved_authority(platform: str, domain: str) -> SourceAuthority:
    """The most a page can be assumed to be until a reviewer says otherwise."""
    if platform == "github":
        return SourceAuthority.REPOSITORY
    if platform != "web" or domain in _PERSONAL_HOSTS:
        return SourceAuthority.PERSONAL
    return SourceAuthority.INDEPENDENT


def add_source(
    db: Session,
    url: str,
    *,
    authority: SourceAuthority,
    title: str | None = None,
    published_at: date | None = None,
    excerpt: str | None = None,
    content_text: str | None = None,
    licensed: bool = False,  # the text came from the platform's own API
) -> Source:
    """Register a source, or record that a known one was observed again."""
    try:
        canonical = canonical_url(url)
    except ValueError as exc:
        raise RuleViolation(str(exc)) from exc
    if authority == SourceAuthority.INDEPENDENT:
        authority = retrieved_authority(platform_of(canonical), publisher_domain(canonical))
    source = db.scalar(select(Source).where(Source.canonical_url == canonical))
    if source:
        source.observation_count += 1
        source.last_seen_at = datetime.now(UTC)
        source.title = source.title or title
        source.excerpt = source.excerpt or excerpt
        # A snippet-only source gains weight once the page itself has been seen.
        if source.authority == SourceAuthority.SEARCH_RESULT:
            source.authority = authority
        if content_text and (licensed or not is_restricted(canonical)):
            source.content_text = content_text
            source.content_hash = hashlib.sha256(content_text.encode()).hexdigest()
            source.retrieval_status = "fetched"
        return source
    if is_restricted(canonical) and not licensed:
        content_text = None
    source = Source(
        url=url,
        canonical_url=canonical,
        title=title,
        platform=platform_of(canonical),
        publisher_domain=publisher_domain(canonical),
        authority=authority,
        published_at=published_at,
        excerpt=excerpt,
        content_text=content_text,
        content_hash=hashlib.sha256(content_text.encode()).hexdigest() if content_text else None,
        retrieval_status="fetched" if content_text else "not_fetched",
    )
    db.add(source)
    db.flush()
    return source


def get_record(db: Session, subject_type: str, subject_id: uuid.UUID) -> Record:
    model = RECORD_TYPES.get(subject_type)
    if model is None:
        raise RuleViolation(f"Unknown record type: {subject_type}")
    record = db.get(model, subject_id)
    if record is None:
        raise NotFound(f"No {subject_type} with id {subject_id}")
    return record


def evidence_for(db: Session, claim_id: uuid.UUID) -> list[tuple[ClaimEvidence, Source]]:
    stmt = (
        select(ClaimEvidence, Source)
        .join(Source, Source.id == ClaimEvidence.source_id)
        .where(ClaimEvidence.claim_id == claim_id)
        .order_by(ClaimEvidence.created_at)
    )
    return [(e, s) for e, s in db.execute(stmt)]


def is_published(db: Session, source_id: uuid.UUID) -> bool:
    """True when the source backs at least one record readers can see."""
    claims = db.scalars(
        select(Claim)
        .join(ClaimEvidence, ClaimEvidence.claim_id == Claim.id)
        .where(ClaimEvidence.source_id == source_id, Claim.retracted.is_(False))
    )
    return any(
        get_record(db, c.subject_type, c.subject_id).review_state == ReviewState.APPROVED
        for c in claims
    )


def live_claims(
    db: Session, subject_type: str, subject_id: uuid.UUID, predicate: str | None = None
) -> list[Claim]:
    stmt = select(Claim).where(
        Claim.subject_type == subject_type,
        Claim.subject_id == subject_id,
        Claim.retracted.is_(False),
    )
    if predicate:
        stmt = stmt.where(Claim.predicate == predicate)
    return list(db.scalars(stmt.order_by(Claim.created_at)))


def _revise(db: Session, claim: Claim, actor: str, reason: str | None) -> None:
    db.add(
        ClaimRevision(
            claim_id=claim.id,
            previous={
                "value": claim.value,
                "status": claim.status,
                "confidence": claim.confidence,
                "retracted": claim.retracted,
            },
            changed_by=actor,
            reason=reason,
        )
    )


def _confidence(db: Session, claim: Claim) -> float:
    """A system assessment of evidence quality. It never changes the status."""
    support = [s for e, s in evidence_for(db, claim.id) if e.stance == Stance.SUPPORTS]
    authorities = {s.authority for s in support}
    independent = {
        s.publisher_domain for s in support if s.authority == SourceAuthority.INDEPENDENT
    }
    if SourceAuthority.OFFICIAL in authorities:
        score = 0.95
    elif len(independent) >= 2:
        score = 0.85
    elif SourceAuthority.REPOSITORY in authorities:
        score = 0.7
    elif independent:
        score = 0.65
    elif SourceAuthority.PERSONAL in authorities:
        score = 0.5
    else:
        score = 0.2 if support else 0.0
    return min(score, 0.4) if claim.status == VS.CONFLICTING else score


def check_status_allowed(db: Session, claim: Claim, status: VS, reason: str | None) -> None:
    if status not in _SUPPORTED:
        return
    evidence = evidence_for(db, claim.id)
    support = [
        s
        for e, s in evidence
        if e.stance == Stance.SUPPORTS and s.authority != SourceAuthority.SEARCH_RESULT
    ]
    if not support:
        raise RuleViolation("A search snippet alone cannot support a claim")
    if claim.predicate in SINGLE_VALUED:
        others = live_claims(db, claim.subject_type, claim.subject_id, claim.predicate)
        if any(c.id != claim.id for c in others):
            raise RuleViolation("Retract the competing claims before accepting this one")
    if status == VS.SELF_REPORTED:
        return
    if any(e.stance == Stance.CONTRADICTS for e, _ in evidence) and not reason:
        raise RuleViolation("Contradicting evidence exists: give a reason for overruling it")
    # Two posts on one platform share a domain, so they never count as independent.
    # A README is written by the team, so it can't independently back an outcome.
    counted = {SourceAuthority.INDEPENDENT}
    if claim.predicate not in ("placement", "prize"):
        counted.add(SourceAuthority.REPOSITORY)
    domains = {s.publisher_domain for s in support if s.authority in counted}
    if status == VS.VERIFIED:
        if not any(s.authority == SourceAuthority.OFFICIAL for s in support) and len(domains) < 2:
            raise RuleViolation("Verified needs an official source or two independent publishers")
    elif len(domains) < 2:
        raise RuleViolation("Corroborated needs two independent publishers")


def dependants(db: Session, record_type: str, record_id: uuid.UUID) -> list[tuple[str, Record]]:
    """Records that point at this one."""
    table = RECORD_TYPES[record_type].__tablename__
    found = []
    for name, model in RECORD_TYPES.items():
        for column in model.__table__.columns:
            if column.key != "merged_into_id" and any(
                k.column.table.name == table for k in column.foreign_keys
            ):
                stmt = select(model).where(getattr(model, column.key) == record_id)
                found += [(name, r) for r in db.scalars(stmt)]
    return found


def unpublish(db: Session, record_type: str, record: Record) -> None:
    """Withdraw a record and everything published on top of it."""
    record.review_state = ReviewState.UNRESOLVED
    db.flush()
    for name, child in dependants(db, record_type, record.id):
        if child.review_state == ReviewState.APPROVED:
            unpublish(db, name, child)


def sync_record(db: Session, claim: Claim) -> None:
    """Reflect claim state onto the record: status always, value once it is accepted."""
    record = get_record(db, claim.subject_type, claim.subject_id)
    if claim.status in _SUPPORTED and not claim.retracted:
        if claim.predicate == PRIMARY_PREDICATE.get(claim.subject_type):
            for key, value in claim.value.items():
                setattr(record, key, value)
        elif claim.subject_type == "edition" and claim.predicate in ("start_date", "end_date"):
            setattr(record, claim.predicate, date.fromisoformat(claim.value["date"]))
    primary = PRIMARY_PREDICATE.get(claim.subject_type, "exists")
    if claim.predicate != primary:
        return
    claims = live_claims(db, claim.subject_type, claim.subject_id, primary)
    if not claims and record.review_state == ReviewState.APPROVED:
        # Nothing supports it any more, so it stops being published.
        unpublish(db, claim.subject_type, record)
    if any(c.status == VS.CONFLICTING for c in claims):
        record.verification_status = VS.CONFLICTING
    elif len(claims) == 1:
        record.verification_status = claims[0].status
    else:
        record.verification_status = VS.UNVERIFIED


def add_claim(
    db: Session,
    *,
    subject_type: str,
    subject_id: uuid.UUID,
    predicate: str,
    value: dict,
    source_ids: list[uuid.UUID],
    actor: str,
    stance: Stance = Stance.SUPPORTS,
    excerpt: str | None = None,
) -> Claim:
    if not source_ids:
        raise RuleViolation("Every claim needs at least one source")
    get_record(db, subject_type, subject_id)
    for source_id in source_ids:
        if db.get(Source, source_id) is None:
            raise NotFound(f"No source with id {source_id}")
    value = _normalise_value(predicate, value)
    value_hash = _hash(value)
    claim = db.scalar(
        select(Claim).where(
            Claim.subject_type == subject_type,
            Claim.subject_id == subject_id,
            Claim.predicate == predicate,
            Claim.value_hash == value_hash,
        )
    )
    if claim is None:
        claim = Claim(
            subject_type=subject_type,
            subject_id=subject_id,
            predicate=predicate,
            value=value,
            value_hash=value_hash,
        )
        if stance == Stance.CONTRADICTS:
            raise RuleViolation("Contradicting evidence must target a claim that was made")
        db.add(claim)
        db.flush()
    elif claim.retracted:
        _revise(db, claim, actor, "restated with new evidence")
        claim.retracted = False
        claim.status = VS.UNVERIFIED
    for source_id in dict.fromkeys(source_ids):
        exists = db.scalar(
            select(ClaimEvidence.id).where(
                ClaimEvidence.claim_id == claim.id,
                ClaimEvidence.source_id == source_id,
                ClaimEvidence.stance == stance,
            )
        )
        if not exists:
            db.add(
                ClaimEvidence(
                    claim_id=claim.id, source_id=source_id, stance=stance, excerpt=excerpt
                )
            )
    db.flush()
    if stance == Stance.CONTRADICTS and claim.status != VS.CONFLICTING:
        _revise(db, claim, actor, "contradicting evidence was added")
        claim.status = VS.CONFLICTING
        _open_conflict(db, claim)
    claim.confidence = _confidence(db, claim)
    if predicate in SINGLE_VALUED:
        _flag_conflicts(db, claim, actor)
    sync_record(db, claim)
    audit.record(db, actor, "claim.add", subject_type, subject_id, {"predicate": predicate})
    return claim


def _flag_conflicts(db: Session, claim: Claim, actor: str) -> None:
    claims = live_claims(db, claim.subject_type, claim.subject_id, claim.predicate)
    if len(claims) < 2:
        return
    for other in claims:
        if other.status != VS.CONFLICTING:
            _revise(db, other, actor, "a different value was claimed")
            other.status = VS.CONFLICTING
            other.confidence = _confidence(db, other)
    _open_conflict(db, claim)


def _open_conflict(db: Session, claim: Claim) -> None:
    open_task = db.scalar(
        select(ReviewTask.id).where(
            ReviewTask.kind == ReviewTaskKind.CONFLICT,
            ReviewTask.status == TaskStatus.OPEN,
            ReviewTask.subject_type == claim.subject_type,
            ReviewTask.subject_id == claim.subject_id,
        )
    )
    if not open_task:
        db.add(
            ReviewTask(
                kind=ReviewTaskKind.CONFLICT,
                subject_type=claim.subject_type,
                subject_id=claim.subject_id,
                details={"predicate": claim.predicate},
            )
        )


def _close_settled_conflicts(db: Session, claim: Claim, reviewer: str) -> None:
    if len(live_claims(db, claim.subject_type, claim.subject_id, claim.predicate)) > 1:
        return
    tasks = db.scalars(
        select(ReviewTask).where(
            ReviewTask.kind == ReviewTaskKind.CONFLICT,
            ReviewTask.status == TaskStatus.OPEN,
            ReviewTask.subject_type == claim.subject_type,
            ReviewTask.subject_id == claim.subject_id,
        )
    )
    for task in tasks:
        if task.details.get("predicate") == claim.predicate:
            task.status = TaskStatus.RESOLVED
            task.resolution = "competing claim retracted"
            task.resolved_by = reviewer


def get_claim(db: Session, claim_id: uuid.UUID) -> Claim:
    claim = db.get(Claim, claim_id)
    if claim is None:
        raise NotFound(f"No claim with id {claim_id}")
    return claim


def set_status(
    db: Session, claim_id: uuid.UUID, status: VS, reviewer: str, reason: str | None = None
) -> Claim:
    claim = get_claim(db, claim_id)
    if claim.retracted:
        raise RuleViolation("A retracted claim cannot be re-verified; restate it with evidence")
    check_status_allowed(db, claim, status, reason)
    _revise(db, claim, reviewer, reason)
    claim.status = status
    claim.confidence = _confidence(db, claim)
    claim.reviewed_at = datetime.now(UTC)
    claim.reviewed_by = reviewer
    db.flush()
    sync_record(db, claim)
    audit.record(
        db, reviewer, "claim.status", claim.subject_type, claim.subject_id, {"status": status}
    )
    return claim


def retract(db: Session, claim_id: uuid.UUID, reviewer: str, reason: str) -> Claim:
    claim = get_claim(db, claim_id)
    _revise(db, claim, reviewer, reason)
    claim.retracted = True
    claim.reviewed_at = datetime.now(UTC)
    claim.reviewed_by = reviewer
    db.flush()
    sync_record(db, claim)
    _close_settled_conflicts(db, claim, reviewer)
    audit.record(
        db, reviewer, "claim.retract", claim.subject_type, claim.subject_id, {"reason": reason}
    )
    return claim
