"""Publication decisions: what readers are allowed to see."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, RuleViolation
from app.models import Record, ReviewTask
from app.models.enums import ReviewState, ReviewTaskKind, TaskStatus
from app.models.enums import VerificationStatus as VS
from app.services import audit, evidence, records

_PUBLISHABLE = (VS.VERIFIED, VS.CORROBORATED, VS.SELF_REPORTED)


def decide(
    db: Session, record_type: str, record_id: uuid.UUID, decision: str, reviewer: str, reason: str
) -> Record:
    record = evidence.get_record(db, record_type, record_id)
    if record.review_state == ReviewState.MERGED:
        raise Conflict("That record was merged; decide on the surviving record")
    if decision == "request_evidence":
        db.add(
            ReviewTask(
                kind=ReviewTaskKind.EVIDENCE_REQUEST,
                subject_type=record_type,
                subject_id=record_id,
                details={"request": reason},
            )
        )
    elif decision == "approve":
        if record.verification_status not in _PUBLISHABLE:
            raise RuleViolation(
                f"Assess the evidence first: status is {record.verification_status}"
            )
        for name, parent in records.parents(db, record):
            if parent.review_state != ReviewState.APPROVED:
                raise RuleViolation(f"Approve the referenced {name} {parent.id} first")
        record.review_state = ReviewState.APPROVED
    else:
        if any(
            r.review_state == ReviewState.APPROVED
            for _, r in evidence.dependants(db, record_type, record_id)
        ):
            raise Conflict("Approved records depend on this one; withdraw them first")
        record.review_state = (
            ReviewState.REJECTED if decision == "reject" else ReviewState.UNRESOLVED
        )
    db.flush()
    audit.record(db, reviewer, f"review.{decision}", record_type, record_id, {"reason": reason})
    return record


def open_tasks(db: Session, kind: ReviewTaskKind | None, limit: int) -> list[ReviewTask]:
    stmt = select(ReviewTask).where(ReviewTask.status == TaskStatus.OPEN)
    if kind:
        stmt = stmt.where(ReviewTask.kind == kind)
    return list(db.scalars(stmt.order_by(ReviewTask.created_at).limit(limit)))


def resolve_task(db: Session, task_id: uuid.UUID, resolution: str, reviewer: str) -> ReviewTask:
    task = db.get(ReviewTask, task_id)
    if task is None:
        raise NotFound(f"No review task with id {task_id}")
    if task.status == TaskStatus.RESOLVED:
        raise Conflict("That task is already resolved")
    task.status = TaskStatus.RESOLVED
    task.resolution = resolution
    task.resolved_by = reviewer
    db.flush()
    audit.record(db, reviewer, "task.resolve", task.subject_type, task.subject_id)
    return task
