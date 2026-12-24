"""Research jobs: what ran, with what result, and what failed."""

import logging
import re
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.errors import RuleViolation
from app.discovery import query_generator
from app.discovery.base import ProviderError
from app.discovery.compliance import ComplianceAdapter
from app.discovery.firecrawl import FirecrawlAdapter
from app.discovery.github import GitHubAdapter
from app.discovery.tavily import TavilyAdapter
from app.discovery.teapawt import TeapawtScraper
from app.discovery.urls import is_restricted
from app.discovery.x import XAdapter
from app.extraction.extractor import ClaudeExtractor
from app.models import Hackathon, ResearchJob, Source
from app.models.enums import JobStatus, ReviewState
from app.research import promote, removal
from app.services import ingestion

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 4
# Longer than the task time limit, so a job still "running" after this lost its worker.
ABANDONED_AFTER = timedelta(minutes=20)


class _Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DiscoveryParams(_Params):
    queries: list[str] = []  # empty means "generate them"
    max_queries: int = Field(20, ge=1, le=200)
    follow: bool = False  # retrieve and extract new sources too
    max_follow: int = Field(10, ge=0, le=100)


class EventDiscoveryParams(DiscoveryParams):
    event_name: str = Field(min_length=3)


class XParams(_Params):
    queries: list[str] = []  # empty means "generate them"
    max_posts: int | None = Field(None, ge=10, le=20000)  # None means the configured cap
    follow: bool = True  # extract and publish the posts that report something


class SourceParams(_Params):
    source_id: uuid.UUID
    follow: bool = False


class RefreshParams(_Params):
    stale_days: int = Field(7, ge=1, le=365)
    max_sources: int = Field(20, ge=1, le=200)


PARAMS: dict[str, type[_Params]] = {
    "discover_events": DiscoveryParams,
    "discover_projects": EventDiscoveryParams,
    "search_github": DiscoveryParams,
    "search_x": XParams,
    "search_linkedin": DiscoveryParams,
    "remove_deleted": _Params,
    "crawl_source": SourceParams,
    "extract_source": SourceParams,
    "refresh_sources": RefreshParams,
}
JobKind = Literal[
    "discover_events",
    "discover_projects",
    "search_github",
    "search_x",
    "search_linkedin",
    "remove_deleted",
    "crawl_source",
    "extract_source",
    "refresh_sources",
]


class Providers:
    """Built lazily so a missing key only fails the jobs that need it."""

    def __init__(self, settings: Settings):
        self.settings = settings

    def web_search(self):
        return TavilyAdapter(self.settings.tavily_api_key)

    def github(self):
        return GitHubAdapter(self.settings.github_token)

    def x(self):
        return XAdapter(self.settings.x_bearer_token)

    def teapawt(self):
        return TeapawtScraper(self.settings.teapawt_url, pause=self.settings.teapawt_pause_seconds)

    def compliance(self):
        return ComplianceAdapter(self.settings.x_bearer_token)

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
        for query, found in (summary or {}).get("yield_by_query", {}).items():
            yields.pop(query, None)  # so the order is least recently run first
            yields[query] = found
    return yields


def past_cursors(db: Session) -> dict[str, dict]:
    """Where each X query got to, so the same posts aren't bought twice."""
    cursors: dict[str, dict] = {}
    stmt = (
        select(ResearchJob.result_summary)
        .where(ResearchJob.status == JobStatus.SUCCEEDED, ResearchJob.kind == "search_x")
        .order_by(ResearchJob.finished_at)
    )
    for summary in db.scalars(stmt):
        cursors.update((summary or {}).get("cursors", {}))
    return cursors


def past_accounts(db: Session) -> dict[str, dict]:
    """How far each account's timeline has been read, least recently read first."""
    cursors: dict[str, dict] = {}
    stmt = (
        select(ResearchJob.result_summary)
        .where(ResearchJob.status == JobStatus.SUCCEEDED, ResearchJob.kind == "search_x")
        .order_by(ResearchJob.finished_at)
    )
    for summary in db.scalars(stmt):
        for account, state in (summary or {}).get("account_cursors", {}).items():
            cursors.pop(account, None)
            cursors[account] = state
    return cursors


def _posts_held(db: Session) -> dict[str, Source]:
    """Every X post still on file, by post ID, longest unchecked first."""
    stmt = (
        select(Source)
        .where(Source.platform == "x", Source.retrieval_status != removal.REMOVED)
        .order_by(Source.last_checked_at.nulls_first(), Source.collected_at)
    )
    found = {}
    for source in db.scalars(stmt):
        if match := re.search(r"/status/(\d+)", source.canonical_url):
            found[match[1]] = source
    return found


def _pending_compliance(db: Session) -> str | None:
    """The X compliance job started by the last run and not yet collected."""
    summary = db.scalar(
        select(ResearchJob.result_summary)
        .where(ResearchJob.status == JobStatus.SUCCEEDED, ResearchJob.kind == "remove_deleted")
        .order_by(ResearchJob.finished_at.desc())
        .limit(1)
    )
    return (summary or {}).get("pending")


def _remove_deleted(db: Session, job: ResearchJob, providers: Providers) -> tuple[dict, list]:
    """Ask X which posts are gone. If X can't say, ask the fallback about some of them."""
    held = _posts_held(db)
    pending, gone, failed, checked_by = _pending_compliance(db), [], None, "x"
    try:
        x = providers.compliance()
        if pending:
            answer = x.gone(pending)
            if answer is not None:
                gone, pending = answer, None
        elif held:
            pending = x.start(list(held))
    except ProviderError as exc:
        failed, pending, checked_by = str(exc), None, "teapawt"
        fallback = providers.teapawt()
        for post_id, source in list(held.items())[: providers.settings.removal_checks_per_run]:
            try:
                if fallback.is_gone(post_id):
                    gone.append(post_id)
            except ProviderError as lookup:
                if not gone:
                    raise ProviderError(f"{exc}; {lookup}", retryable=True) from lookup
                break
            source.last_checked_at = datetime.now(UTC)
    removed = [held[i] for i in gone if i in held]
    deleted: Counter = Counter()
    for source in removed:
        deleted.update(removal.remove_source(db, source))
    summary = {
        "posts_held": len(held),
        "checked_by": checked_by,
        "posts_removed": len(removed),
        "records_deleted": dict(deleted),
        "pending": pending,
        "x_error": failed,
    }
    if removed and providers.settings.auto_publish:
        summary["publishing"] = promote.promote(db)  # what other sources still support
    return summary, []


def _series(db: Session) -> list[str]:
    """Hackathons already found, so their other editions are searched for too."""
    stmt = select(Hackathon.name).where(Hackathon.review_state == ReviewState.APPROVED)
    return list(db.scalars(stmt.order_by(Hackathon.created_at)))


def _search_x(db: Session, job: ResearchJob, providers: Providers) -> tuple[dict, list]:
    """Search X. If its API can't be used, read organisers' timelines on teapawt instead."""
    params = XParams.model_validate(job.params)
    settings = providers.settings
    try:
        summary = ingestion.run_x_search(
            db,
            providers.x(),
            params.queries
            or query_generator.x_queries(
                _series(db), ingestion.mentioned_tags(db, settings.max_tags)
            ),
            cursors=past_cursors(db),
            budget=params.max_posts or settings.x_max_posts_per_run,
            since=settings.x_since,
        )
    except ProviderError as exc:
        if not settings.teapawt_url:
            raise
        read = past_accounts(db)
        accounts = [a.lower() for a in settings.watch_accounts]
        accounts += ingestion.mentioned_accounts(db, settings.max_mentioned_accounts)
        order = list(read)  # never read first, then the longest ago
        accounts = sorted(
            dict.fromkeys(accounts), key=lambda a: order.index(a) if a in order else -1
        )
        summary = ingestion.run_timelines(
            db,
            providers.teapawt(),
            accounts,
            cursors=read,
            budget=settings.teapawt_pages_per_run,
            since=settings.x_since,
        )
        summary["x_error"] = str(exc)
    found = summary.pop("source_ids_to_extract")
    follow = [("extract_source", {"source_id": s}) for s in found] if params.follow else []
    return summary, follow


def _search_linkedin(db: Session, job: ResearchJob, providers: Providers) -> tuple[dict, list]:
    params = DiscoveryParams.model_validate(job.params)
    queries = params.queries
    if not queries:
        tags = ingestion.mentioned_tags(db, providers.settings.max_tags)
        tags += query_generator.series_tags(_series(db))
        unique = list({t.lower(): t for t in tags}.values())
        queries = query_generator.linkedin_queries(unique, past_yields(db), params.max_queries)
    summary = ingestion.run_linkedin_search(
        db, providers.web_search(), queries[: params.max_queries]
    )
    found = summary.pop("source_ids_to_extract")[: params.max_follow]
    follow = [("extract_source", {"source_id": s}) for s in found] if params.follow else []
    return summary, follow


def _discover(db: Session, job: ResearchJob, providers: Providers) -> tuple[dict, list]:
    params = PARAMS[job.kind].model_validate(job.params)
    queries = params.queries
    if not queries:
        if job.kind == "discover_projects":
            queries = query_generator.event_queries(params.event_name)
        elif job.kind == "search_github":
            queries = [f"hackathon {p}" for p in ("Nigeria", "Lagos", "Abuja", "Enugu", "Ogun")]
        else:
            queries = query_generator.generate(
                params.max_queries, yields=past_yields(db), series=_series(db)
            )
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


def _refresh(db: Session, job: ResearchJob) -> tuple[dict, list]:
    params = RefreshParams.model_validate(job.params)
    due = ingestion.due_for_refresh(db, params.stale_days, params.max_sources)
    for source in due:
        # Marked now so a page that keeps failing waits its turn like the others.
        source.last_checked_at = datetime.now(UTC)
    follow = [("crawl_source", {"source_id": str(s.id), "follow": True}) for s in due]
    return {"queued": len(due)}, follow


def _execute(db: Session, job: ResearchJob, providers: Providers) -> tuple[dict, list]:
    if job.kind == "crawl_source":
        source_id = uuid.UUID(job.params["source_id"])
        summary = ingestion.crawl_source(db, providers.crawler(), source_id)
        follow = []
        if job.params["follow"] and summary["changed"]:  # an unchanged page costs no model call
            follow = [("extract_source", {"source_id": str(source_id)})]
        return summary, follow
    if job.kind == "extract_source":
        source_id = uuid.UUID(job.params["source_id"])
        summary = ingestion.extract_source(db, providers.extractor(), source_id, job.id)
        if providers.settings.auto_publish:
            summary["publishing"] = promote.promote(db)
        return summary, []
    if job.kind == "search_x":
        return _search_x(db, job, providers)
    if job.kind == "search_linkedin":
        return _search_linkedin(db, job, providers)
    if job.kind == "remove_deleted":
        return _remove_deleted(db, job, providers)
    if job.kind == "refresh_sources":
        return _refresh(db, job)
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
        if job is None:
            return JobStatus.FAILED
        running = job.status == JobStatus.RUNNING
        if job.status == JobStatus.SUCCEEDED or (
            running and datetime.now(UTC) - job.started_at < ABANDONED_AFTER
        ):
            return job.status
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
