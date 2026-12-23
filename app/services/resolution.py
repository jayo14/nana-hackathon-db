"""Identity matching and merging.

Exact identifiers match. Similar names only ever open a review task: nothing here
merges two records without a person deciding to.
"""

import re
import uuid
from urllib.parse import urlsplit

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, RuleViolation
from app.discovery.urls import canonical_url, platform_of
from app.models import (
    RECORD_TYPES,
    Base,
    Claim,
    EntityIdentifier,
    MergeHistory,
    Record,
    ReviewTask,
)
from app.models.enums import ReviewState, ReviewTaskKind
from app.services import audit, evidence

MERGEABLE = ("person", "organization", "team", "project")
NAMED = ("person", "organization", "team", "project", "hackathon")
SIMILARITY_THRESHOLD = 0.55


def normalise_identifier(platform: str, value: str) -> tuple[str, str | None]:
    """Return (comparable value, profile URL) for a handle or URL."""
    platform, value = platform.lower(), value.strip()
    if platform not in ("github", "linkedin", "x", "instagram", "website"):
        raise RuleViolation(f"Unknown identifier platform: {platform}")
    is_url = value.startswith(("http://", "https://"))
    if platform == "website":
        url = canonical_url(value if is_url else f"https://{value}")
        return url.lower(), url
    if is_url:
        if platform_of(value) != platform:
            raise RuleViolation(f"That is not a {platform} URL")
        parts = [p for p in urlsplit(value).path.split("/") if p]
        if platform == "linkedin" and parts[:1] in (["in"], ["company"]):
            parts = parts[1:]
        value = parts[0] if parts else ""
    handle = value.lstrip("@").lower()
    if not re.fullmatch(r"[\w.\-%]{1,100}", handle):
        raise RuleViolation(f"Not a usable {platform} handle")
    base = {
        "github": "https://github.com/",
        "linkedin": "https://linkedin.com/in/",
        "x": "https://x.com/",
        "instagram": "https://instagram.com/",
    }[platform]
    return handle, base + handle


def find_identifier(db: Session, platform: str, value: str) -> EntityIdentifier | None:
    value, _ = normalise_identifier(platform, value)
    return db.scalar(
        select(EntityIdentifier).where(
            EntityIdentifier.platform == platform.lower(), EntityIdentifier.value == value
        )
    )


def _open_task(db: Session, kind, subject_type: str, subject_id: uuid.UUID, details: dict):
    task = ReviewTask(kind=kind, subject_type=subject_type, subject_id=subject_id, details=details)
    db.add(task)
    db.flush()
    return task


def add_identifier(
    db: Session,
    entity_type: str,
    entity_id: uuid.UUID,
    platform: str,
    value: str,
    source_id: uuid.UUID,
    actor: str,
) -> tuple[EntityIdentifier | None, ReviewTask | None]:
    """Attach an identifier. If another record owns it, open a duplicate review instead."""
    evidence.get_record(db, entity_type, entity_id)
    existing = find_identifier(db, platform, value)
    if existing:
        if (existing.entity_type, existing.entity_id) == (entity_type, entity_id):
            return existing, None
        task = _open_task(
            db,
            ReviewTaskKind.DUPLICATE,
            entity_type,
            entity_id,
            {
                "match": "identifier",
                "platform": existing.platform,
                "value": existing.value,
                "other_type": existing.entity_type,
                "other_ids": [str(existing.entity_id)],
            },
        )
        return None, task
    normalised, url = normalise_identifier(platform, value)
    identifier = EntityIdentifier(
        entity_type=entity_type,
        entity_id=entity_id,
        platform=platform.lower(),
        value=normalised,
        url=url,
        source_id=source_id,
    )
    db.add(identifier)
    db.flush()
    audit.record(db, actor, "identifier.add", entity_type, entity_id, {"platform": platform})
    return identifier, None


def flag_similar_names(db: Session, record_type: str, record: Record) -> ReviewTask | None:
    if record_type not in NAMED:
        return None
    model = RECORD_TYPES[record_type]
    score = func.similarity(func.lower(model.name), record.name.lower())
    words = sorted(record.name.lower().split())
    rows = db.execute(
        select(model.id, model.name, score)
        .where(
            model.id != record.id,
            model.review_state.not_in([ReviewState.MERGED, ReviewState.REJECTED]),
        )
        # "John Samuel" and "Samuel John" should surface together.
        .where(
            (score >= SIMILARITY_THRESHOLD)
            | (func.lower(model.name) == " ".join(reversed(record.name.lower().split())))
            | (func.lower(model.name) == " ".join(words))
        )
        .order_by(score.desc())
        .limit(5)
    ).all()
    if not rows:
        return None
    return _open_task(
        db,
        ReviewTaskKind.DUPLICATE,
        record_type,
        record.id,
        {
            "match": "name",
            "other_type": record_type,
            "other_ids": [str(r[0]) for r in rows],
            "scores": [round(float(r[2]), 2) for r in rows],
        },
    )


def _references(record_type: str):
    """Every (model, column name) holding a foreign key to this record type."""
    table = RECORD_TYPES[record_type].__tablename__
    for mapper in Base.registry.mappers:
        for column in mapper.local_table.columns:
            if column.key != "merged_into_id" and any(
                k.column.table.name == table for k in column.foreign_keys
            ):
                yield mapper.class_, column.key


def merge(
    db: Session,
    record_type: str,
    source_id: uuid.UUID,
    target_id: uuid.UUID,
    actor: str,
    reason: str,
) -> MergeHistory:
    """Fold source into target, remembering every moved row so it can be undone."""
    if record_type not in MERGEABLE:
        raise RuleViolation(f"{record_type} records cannot be merged")
    if source_id == target_id:
        raise RuleViolation("Cannot merge a record into itself")
    source = evidence.get_record(db, record_type, source_id)
    target = evidence.get_record(db, record_type, target_id)
    if ReviewState.MERGED in (source.review_state, target.review_state):
        raise Conflict("One of these records is already merged")
    if source.review_state == ReviewState.APPROVED != target.review_state:
        raise Conflict("Approve the surviving record before merging a published one into it")
    moved: list[list[str]] = []
    rows = [
        (row, column, source_id)
        for model, column in _references(record_type)
        for row in db.scalars(select(model).where(getattr(model, column) == source_id))
    ]
    rows += [
        (row, "entity_id", source_id)
        for row in db.scalars(
            select(EntityIdentifier).where(EntityIdentifier.entity_id == source_id)
        )
    ]
    rows += [
        (row, "subject_id", source_id)
        for row in db.scalars(
            select(Claim).where(Claim.subject_id == source_id, Claim.predicate != "exists")
        )
    ]
    for row, column, old in rows:
        table = row.__tablename__
        try:
            with db.begin_nested():
                setattr(row, column, target_id)
                db.flush()
            moved.append([table, column, str(row.id), str(old)])
        except IntegrityError as exc:
            db.refresh(row)
            if table == "submissions":
                raise Conflict(
                    "Both projects are entered in the same edition; reject one entry first"
                ) from exc
            if isinstance(row, Record):
                # The target already has this link, so the duplicate is withdrawn.
                moved.append([table, "review_state", str(row.id), row.review_state])
                row.review_state = ReviewState.REJECTED
    history = MergeHistory(
        entity_type=record_type,
        source_id=source_id,
        target_id=target_id,
        moved=moved,
        previous_state=source.review_state,
        decided_by=actor,
        reason=reason,
    )
    db.add(history)
    source.review_state = ReviewState.MERGED
    source.merged_into_id = target_id
    db.flush()
    audit.record(db, actor, "record.merge", record_type, source_id, {"into": str(target_id)})
    return history


def unmerge(db: Session, history_id: uuid.UUID, actor: str) -> MergeHistory:
    history = db.get(MergeHistory, history_id)
    if history is None:
        raise NotFound(f"No merge with id {history_id}")
    if history.reverted:
        raise Conflict("That merge was already reverted")
    tables = {t.name: t for t in Base.metadata.sorted_tables}
    for table_name, column, row_id, old in history.moved:
        table = tables[table_name]
        value = old if column == "review_state" else uuid.UUID(old)
        db.execute(update(table).where(table.c.id == uuid.UUID(row_id)).values({column: value}))
    source = evidence.get_record(db, history.entity_type, history.source_id)
    source.review_state = ReviewState(history.previous_state)
    source.merged_into_id = None
    history.reverted = True
    db.flush()
    db.expire_all()
    audit.record(db, actor, "record.unmerge", history.entity_type, history.source_id)
    return history
