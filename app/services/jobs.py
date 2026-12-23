"""Research jobs: what ran, with what result, and what failed."""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.errors import RuleViolation
from app.discovery import query_generator
from app.discovery.base import ProviderError
from app.discovery.firecrawl import FirecrawlAdapter
from app.discovery.github import GitHubAdapter
from app.discovery.tavily import TavilyAdapter
from app.discovery.urls import is_restricted
from app.extraction.extractor import ClaudeExtractor
from app.models import ResearchJob, Source
from app.models.enums import JobStatus
from app.services import ingestion

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 4


class _Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DiscoveryParams(_Params):
    queries: list[str] = []  # empty means "generate them"
    max_queries: int = Field(20, ge=1, le=200)
    follow: bool = False  # retrieve and extract new sources too
    max_follow: int = Field(10, ge=0, le=100)


class EventDiscoveryParams(DiscoveryParams):
    event_name: str = Field(min_length=3)


class SourceParams(_Params):
    source_id: uuid.UUID
    follow: bool = False


PARAMS: dict[str, type[_Params]] = {
    "discover_events": DiscoveryParams,
    "discover_projects": EventDiscoveryParams,
    "search_github": DiscoveryParams,
    "crawl_source": SourceParams,
    "extract_source": SourceParams,
}
JobKind = Literal[
    "discover_events", "discover_projects", "search_github", "crawl_source", "extract_source"
]


class Providers:
    """Built lazily so a missing key only fails the jobs that need it."""

    def __init__(self, settings: Settings):
        self.settings = settings

    def web_search(self):
        return TavilyAdapter(self.settings.tavily_api_key)

    def github(self):
        return GitHubAdapter(self.settings.github_token)

    def crawler(self):
        return FirecrawlAdapter(self.settings.firecrawl_api_key)

    def extractor(self):
        return ClaudeExtractor(self.settings.extraction_model)


def create(db: Session, kind: str, params: dict, priority: int = 5) -> ResearchJob:
    schema = PARAMS.get(kind)
    if schema is None:
        raise RuleViolation(f"Unknown job kind: {kind}")
    try:
        clean = schema.model_validate(params).model_dump(mode="json")
    except ValidationError as exc:
        raise RuleViolation(f"Invalid parameters: {exc.errors()[0]['msg']}") from exc
    job = ResearchJob(kind=kind, params=clean, priority=priority)
    db.add(job)
    db.flush()
    return job


def past_yields(db: Session) -> dict[str, int]:
    """New sources each query found the last time it ran."""
    yields: dict[str, int] = {}
    stmt = (
        select(ResearchJob.result_summary)
        .where(ResearchJob.status == JobStatus.SUCCEEDED)
        .order_by(ResearchJob.finished_at)
    )
    for summary in db.scalars(stmt):
        yields.update((summary or {}).get("yield_by_query", {}))
    return yields


def _discover(db: Session, job: ResearchJob, providers: Providers) -> tuple[dict, list]:
    params = PARAMS[job.kind].model_validate(job.params)
    queries = params.queries
    if not queries:
        if job.kind == "discover_projects":
            queries = query_generator.event_queries(params.event_name)
        elif job.kind == "search_github":
            queries = [f"hackathon {p}" for p in ("Nigeria", "Lagos", "Abuja", "Enugu", "Ogun")]
        else:
            queries = query_generator.generate(params.max_queries, yields=past_yields(db))
    adapter = providers.github() if job.kind == "search_github" else providers.web_search()
    summary = ingestion.run_discovery(db, adapter, queries[: params.max_queries])
    follow_ups = []
    if params.follow:
        for source_id in summary["new_source_ids"]:
            if len(follow_ups) >= params.max_follow:
                break
            source = db.get(Source, uuid.UUID(source_id))
            if not is_restricted(source.canonical_url):
                follow_ups.append(("crawl_source", {"source_id": source_id, "follow": True}))
    return summary, follow_ups


def _execute(db: Session, job: ResearchJob, providers: Providers) -> tuple[dict, list]:
    if job.kind == "crawl_source":
        source_id = uuid.UUID(job.params["source_id"])
        summary = ingestion.crawl_source(db, providers.crawler(), source_id)
        follow = [("extract_source", {"source_id": str(source_id)})] if job.params["follow"] else []
        return summary, follow
    if job.kind == "extract_source":
        source_id = uuid.UUID(job.params["source_id"])
        return ingestion.extract_source(db, providers.extractor(), source_id, job.id), []
    return _discover(db, job, providers)


def run(
    maker: sessionmaker[Session],
    job_id: uuid.UUID,
    providers: Providers | None = None,
    dispatch: Callable[[uuid.UUID, int], None] | None = None,
) -> JobStatus:
    """Execute one job. Returns RETRYING when the caller should try it again."""
    providers = providers or Providers(get_settings())
    with maker.begin() as db:
        job = db.get(ResearchJob, job_id, with_for_update=True)
        if job is None or job.status in (JobStatus.SUCCEEDED, JobStatus.RUNNING):
            return job.status if job else JobStatus.FAILED
        job.status = JobStatus.RUNNING
        job.attempts += 1
        job.started_at = datetime.now(UTC)
        job.error = None

    try:
        with maker.begin() as db:
            job = db.get(ResearchJob, job_id)
            summary, follow_ups = _execute(db, job, providers)
            children = [create(db, k, p, job.priority) for k, p in follow_ups]
            job.status = JobStatus.SUCCEEDED
            job.result_summary = summary
            job.finished_at = datetime.now(UTC)
    except Exception as exc:
        log.exception("research job %s failed", job_id)
        with maker.begin() as db:
            job = db.get(ResearchJob, job_id)
            retry = isinstance(exc, ProviderError) and exc.retryable
            job.status = (
                JobStatus.RETRYING if retry and job.attempts < MAX_ATTEMPTS else JobStatus.FAILED
            )
            job.error = f"{type(exc).__name__}: {exc}"[:2000]
            job.finished_at = datetime.now(UTC)
            return job.status

    if dispatch:
        for child in children:
            dispatch(child.id, child.priority)
    return JobStatus.SUCCEEDED
