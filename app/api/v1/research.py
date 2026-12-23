"""Queue research work and watch it. Nothing here runs inside the request."""

import logging
import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import Conflict, NotFound
from app.core.security import Principal, require
from app.models import ResearchJob
from app.models.enums import JobStatus, Role
from app.services import audit, jobs
from app.services.records import to_dict
from app.workers import tasks

router = APIRouter(prefix="/research/jobs", tags=["research"])
log = logging.getLogger(__name__)


class JobCreate(BaseModel):
    kind: jobs.JobKind
    params: dict = {}
    priority: int = Field(5, ge=0, le=9)


def get_dispatcher():
    return tasks.dispatch


def _send(db: Session, job: ResearchJob, dispatch) -> None:
    db.commit()  # the worker must be able to see the row
    try:
        dispatch(job.id, job.priority)
    except Exception as exc:
        log.exception("could not queue job %s", job.id)
        job.status = JobStatus.FAILED
        job.error = f"Could not reach the queue: {type(exc).__name__}"


@router.post("", status_code=202)
def create_job(
    payload: JobCreate,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.RESEARCHER)),
    dispatch=Depends(get_dispatcher),
) -> dict:
    job = jobs.create(db, payload.kind, payload.params, payload.priority)
    audit.record(db, principal.name, "job.create", "research_job", job.id)
    _send(db, job, dispatch)
    db.flush()
    db.refresh(job)
    return to_dict(job)


@router.get("")
def list_jobs(
    status: JobStatus | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db, scope="function"),
    _: Principal = Depends(require(Role.RESEARCHER)),
) -> dict:
    stmt = select(ResearchJob).order_by(ResearchJob.created_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(ResearchJob.status == status)
    return {"items": [to_dict(j) for j in db.scalars(stmt)]}


@router.post("/{job_id}/retry", status_code=202)
def retry_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db, scope="function"),
    principal: Principal = Depends(require(Role.RESEARCHER)),
    dispatch=Depends(get_dispatcher),
) -> dict:
    job = db.get(ResearchJob, job_id)
    if job is None:
        raise NotFound(f"No job with id {job_id}")
    if job.status != JobStatus.FAILED:
        raise Conflict("Only failed jobs can be retried")
    job.status, job.attempts, job.error = JobStatus.QUEUED, 0, None
    audit.record(db, principal.name, "job.retry", "research_job", job.id)
    _send(db, job, dispatch)
    db.flush()
    db.refresh(job)
    return to_dict(job)
