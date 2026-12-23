import uuid
from datetime import datetime

from sqlalchemy import DateTime, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Entity, fk, str_enum
from app.models.enums import CandidateState, JobStatus, ReviewTaskKind, TaskStatus


class ReviewTask(Entity):
    __tablename__ = "review_tasks"

    kind: Mapped[ReviewTaskKind] = mapped_column(str_enum(ReviewTaskKind))
    status: Mapped[TaskStatus] = mapped_column(
        str_enum(TaskStatus), default=TaskStatus.OPEN, index=True
    )
    subject_type: Mapped[str]
    subject_id: Mapped[uuid.UUID] = mapped_column(index=True)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    resolution: Mapped[str | None]
    resolved_by: Mapped[str | None]


class MergeHistory(Entity):
    __tablename__ = "merge_history"

    entity_type: Mapped[str]
    source_id: Mapped[uuid.UUID] = mapped_column(index=True)
    target_id: Mapped[uuid.UUID] = mapped_column(index=True)
    moved: Mapped[list] = mapped_column(JSONB)  # [[table, column, row_id]], enough to undo
    previous_state: Mapped[str]
    decided_by: Mapped[str]
    reason: Mapped[str]
    reverted: Mapped[bool] = mapped_column(default=False)


class AuditLog(Entity):
    __tablename__ = "audit_log"

    actor: Mapped[str]
    action: Mapped[str]
    subject_type: Mapped[str]
    subject_id: Mapped[uuid.UUID] = mapped_column(index=True)
    changes: Mapped[dict] = mapped_column(JSONB, default=dict)


class ResearchJob(Entity):
    __tablename__ = "research_jobs"

    kind: Mapped[str] = mapped_column(index=True)
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[JobStatus] = mapped_column(str_enum(JobStatus), default=JobStatus.QUEUED)
    priority: Mapped[int] = mapped_column(default=5)
    attempts: Mapped[int] = mapped_column(default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None]
    result_summary: Mapped[dict | None] = mapped_column(JSONB)


class Candidate(Entity):
    """Machine-extracted or submitted data that is NOT yet a canonical record."""

    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("kind", "dedupe_key"),)

    kind: Mapped[str]  # event, project, result, judge
    dedupe_key: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSONB)
    source_id: Mapped[uuid.UUID] = fk("sources")
    job_id: Mapped[uuid.UUID | None] = fk("research_jobs")
    state: Mapped[CandidateState] = mapped_column(
        str_enum(CandidateState), default=CandidateState.PENDING, index=True
    )
    decided_by: Mapped[str | None]
    note: Mapped[str | None]
