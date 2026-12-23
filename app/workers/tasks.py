import uuid

from app.core.database import get_sessionmaker
from app.models.enums import JobStatus
from app.services import jobs
from app.workers.celery_app import celery_app


def dispatch(job_id: uuid.UUID, priority: int = 5) -> None:
    # Redis treats 0 as most urgent; the API treats 9 as most urgent.
    run_job.apply_async(args=[str(job_id)], priority=9 - priority)


@celery_app.task(name="nhi.run_job", bind=True, max_retries=jobs.MAX_ATTEMPTS - 1)
def run_job(self, job_id: str) -> None:
    status = jobs.run(get_sessionmaker(), uuid.UUID(job_id), dispatch=dispatch)
    if status == JobStatus.RETRYING:
        raise self.retry(countdown=30 * 2**self.request.retries)


@celery_app.task(name="nhi.schedule")
def schedule(kind: str, params: dict) -> None:
    with get_sessionmaker().begin() as db:
        job_id = jobs.create(db, kind, params).id
    dispatch(job_id)
