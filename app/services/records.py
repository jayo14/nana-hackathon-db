"""Create, edit and serialise canonical records without losing provenance."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, RuleViolation
from app.core.security import Principal
from app.models import RECORD_TYPES, Base, Location, Record
from app.models.enums import ReviewState, Role
from app.schemas.records import CREATE_SCHEMAS, NIGERIAN_STATES, Create
from app.services import audit, evidence, resolution

_TYPE_BY_TABLE = {model.__tablename__: name for name, model in RECORD_TYPES.items()}
_DEAD = (ReviewState.MERGED, ReviewState.REJECTED)
_CLAIMED_FIELDS = {
    "result": ("placement_type", "rank", "category"),
    "prize": ("amount", "currency", "kind", "description"),
}


def to_dict(record: Base) -> dict:
    return {c.key: getattr(record, c.key) for c in record.__table__.columns}


def _jsonable(value):
    return str(value) if isinstance(value, uuid.UUID | date | Decimal) else value


def parents(db: Session, record: Record):
    """Yield (type, record) for every canonical record this one points at."""
    table: Table = record.__table__
    for column in table.columns:
        if column.key == "merged_into_id":
            continue
        for key in column.foreign_keys:
            name = _TYPE_BY_TABLE.get(key.column.table.name)
            value = getattr(record, column.key)
            if name and value is not None:
                yield name, evidence.get_record(db, name, value)


def _validate(db: Session, record_type: str, record: Record) -> None:
    for name, parent in parents(db, record):
        if parent.review_state in _DEAD:
            raise RuleViolation(f"The referenced {name} is {parent.review_state}")
        track_parent = record_type in ("submission", "judging_assignment")
        if track_parent and name == "challenge_track" and parent.edition_id != record.edition_id:
            raise RuleViolation("That track belongs to a different edition")
    if isinstance(record, Location) and record.country == "Nigeria" and record.state:
        if record.state not in NIGERIAN_STATES:
            raise RuleViolation(f"Unknown Nigerian state: {record.state}")


def _primary_value(record_type: str, record: Record) -> tuple[str, dict]:
    fields = _CLAIMED_FIELDS.get(record_type)
    if not fields:
        return "exists", {"exists": True}
    value = {f: _jsonable(getattr(record, f)) for f in fields}
    return evidence.PRIMARY_PREDICATE[record_type], value


def create(db: Session, record_type: str, data: Create, actor: str) -> Record:
    fields = data.model_dump(exclude={"source_ids", "excerpt"})
    record = RECORD_TYPES[record_type](**fields)
    db.add(record)
    with db.no_autoflush:
        _validate(db, record_type, record)
    db.flush()
    predicate, value = _primary_value(record_type, record)
    evidence.add_claim(
        db,
        subject_type=record_type,
        subject_id=record.id,
        predicate=predicate,
        value=value,
        source_ids=data.source_ids,
        actor=actor,
        excerpt=data.excerpt,
    )
    audit.record(db, actor, "record.create", record_type, record.id)
    resolution.flag_similar_names(db, record_type, record)
    return record


def update(
    db: Session,
    record_type: str,
    record_id: uuid.UUID,
    changes: dict,
    principal: Principal,
    reason: str,
) -> Record:
    """Correct a record. Old values go to the audit log, and re-stated results lose status."""
    record = evidence.get_record(db, record_type, record_id)
    if record.review_state == ReviewState.MERGED:
        raise Conflict("Edit the record this was merged into")
    if record.review_state != ReviewState.CANDIDATE and not principal.can(Role.REVIEWER):
        raise Conflict("Only a reviewer can change a record that has been reviewed")
    schema = CREATE_SCHEMAS[record_type]
    unknown = set(changes) - (set(schema.model_fields) - {"source_ids", "excerpt"})
    if unknown or not changes:
        raise RuleViolation(f"Fields that cannot be edited: {sorted(unknown)}")
    current = {k: getattr(record, k) for k in schema.model_fields if hasattr(record, k)}
    merged = schema.model_validate({**current, **changes, "source_ids": [uuid.uuid4()]})
    previous = {k: _jsonable(getattr(record, k)) for k in changes}
    for key in changes:
        setattr(record, key, getattr(merged, key))
    with db.no_autoflush:
        _validate(db, record_type, record)
    if set(changes) & set(_CLAIMED_FIELDS.get(record_type, ())):
        _restate(db, record_type, record, principal.name, reason)
    db.flush()
    audit.record(
        db,
        principal.name,
        "record.update",
        record_type,
        record.id,
        {"previous": previous, "reason": reason},
    )
    return record


def _restate(db: Session, record_type: str, record: Record, actor: str, reason: str) -> None:
    predicate, value = _primary_value(record_type, record)
    old = evidence.live_claims(db, record_type, record.id, predicate)
    sources = [s.id for c in old for _, s in evidence.evidence_for(db, c.id)]
    for claim in old:
        evidence.retract(db, claim.id, actor, reason)
    evidence.add_claim(
        db,
        subject_type=record_type,
        subject_id=record.id,
        predicate=predicate,
        value=value,
        source_ids=sources,
        actor=actor,
    )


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
