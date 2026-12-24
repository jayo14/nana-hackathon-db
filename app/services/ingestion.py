"""Run discovery and retrieval. Results become sources, never canonical records."""

import hashlib
import re
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from app.discovery.base import CrawlAdapter, ProviderError, SearchAdapter
from app.discovery.urls import RESTRICTED_PLATFORMS, platform_of
from app.discovery.x import PAGE_MIN, collect
from app.extraction.schemas import Extraction
from app.models import Candidate, Source
from app.models.enums import CandidateState, SourceAuthority
from app.services import evidence


def run_discovery(db: Session, adapter: SearchAdapter, queries: list[str], limit: int = 10) -> dict:
    """One failing query is recorded and skipped; it doesn't abort the run."""
    per_query: dict[str, int] = {}
    errors: list[dict] = []
    new_source_ids: list[str] = []
    seen = 0
    for query in queries:
        try:
            items = adapter.search(query, limit)
        except ProviderError as exc:
            errors.append({"query": query, "error": str(exc), "retryable": exc.retryable})
            continue
        new = 0
        for item in items:
            try:
                source = evidence.add_source(
                    db,
                    item.url,
                    authority=item.authority,
                    title=item.title,
                    published_at=item.published_at,
                    excerpt=(item.snippet or "")[:2000] or None,
                )
            except evidence.RuleViolation:
                continue  # not a web URL
            seen += 1
            if source.observation_count in (None, 1):
                new += 1
                new_source_ids.append(str(source.id))
        per_query[query] = new
    if errors and len(errors) == len(queries):
        raise ProviderError(errors[0]["error"], retryable=errors[0]["retryable"])
    return {
        "provider": adapter.name,
        "requests": len(queries),
        "results": seen,
        "new_sources": len(new_source_ids),
        "new_source_ids": new_source_ids,
        "yield_by_query": per_query,
        "errors": errors,
    }


# A post worth a model call says who won or where something is being held.
_REPORTS = re.compile(
    r"\b(won|winners?|winning|champions?|finalists?|runner.?up|1st|2nd|3rd|first place|second place"
    r"|third place|emerged|lagos|abuja|enugu|port harcourt|ogun|yaba|ikeja|lekki)\b|🏆|🥇",
    re.IGNORECASE,
)


def run_x_search(
    db: Session,
    adapters: list,
    queries: list[str],
    *,
    cursors: dict[str, dict],
    budget: int,
    since: date,
) -> dict:
    """Store each post with the date it was made. The budget is shared between the queries.

    `adapters` are tried in order for each query, so a later one covers for one that fails.
    Each keeps its own place, but all share the newest post seen, as post IDs are the same.
    """
    updated, per_query, errors, wanted = {}, {}, [], []
    read, answered = 0, 0
    used: dict[str, int] = {}
    for index, query in enumerate(queries):
        share = (budget - read) // (len(queries) - index)
        if share < PAGE_MIN:
            share = min(PAGE_MIN, budget - read)
        known = cursors.get(query, {})
        newest = max(
            (c["newest"] for c in known.values() if c.get("newest")), key=int, default=None
        )
        for adapter in adapters:
            cursor = {**known.get(adapter.name, {}), "newest": newest}
            try:
                posts, cursor = collect(adapter, query, cursor, share, since)
            except ProviderError as exc:
                errors.append(
                    {
                        "provider": adapter.name,
                        "query": query,
                        "error": str(exc),
                        "retryable": exc.retryable,
                    }
                )
                continue
            answered += 1
            updated[query] = {**known, adapter.name: cursor}
            read += len(posts)
            per_query[query] = len(posts)
            used[adapter.name] = used.get(adapter.name, 0) + len(posts)
            wanted += _store_posts(db, posts)
            break
    if errors and not answered:
        raise ProviderError(errors[0]["error"], retryable=errors[0]["retryable"])
    return {
        "posts_read": read,
        "posts_by_provider": used,
        "posts_by_query": per_query,
        "cursors": updated,
        "errors": errors,
        "source_ids_to_extract": wanted,
    }


def _store_posts(db: Session, posts: list) -> list[str]:
    """Returns the sources that are new and worth extracting."""
    wanted = []
    for post in posts:
        known = db.scalar(select(Source.id).where(Source.canonical_url == post.url))
        source = evidence.add_source(
            db,
            post.url,
            authority=SourceAuthority.PERSONAL,
            title=" ".join(post.text.split())[:120],
            published_at=post.posted,
            content_text=f"Posted on {post.posted.isoformat()}.\n{post.text}",
            licensed=True,
        )
        if not known and _REPORTS.search(post.text):
            wanted.append(str(source.id))
    return wanted


def crawl_source(db: Session, adapter: CrawlAdapter, source_id) -> dict:
    source = db.scalar(select(Source).where(Source.id == source_id))
    if source is None:
        raise ProviderError(f"No source with id {source_id}")
    try:
        page = adapter.fetch(source.canonical_url)
    except ProviderError:
        if platform_of(source.canonical_url) != "web":
            source.retrieval_status = "not_permitted"
        raise
    content_hash = hashlib.sha256(page.text.encode()).hexdigest()
    changed = content_hash != source.content_hash
    source.title = source.title or page.title
    source.content_text = page.text
    source.content_hash = content_hash
    source.last_checked_at = datetime.now(UTC)
    source.retrieval_status = "fetched"
    if source.authority == SourceAuthority.SEARCH_RESULT:
        source.authority = evidence.retrieved_authority(source.platform, source.publisher_domain)
    db.flush()
    return {
        "provider": adapter.name,
        "source_id": str(source.id),
        "characters": len(page.text),
        "changed": changed,
    }


_KINDS = {"events": "event", "judges": "judge", "projects": "project", "results": "result"}
_KEY_FIELDS = {
    "event": ("name", "year"),
    "judge": ("name", "event_name", "role"),
    "project": ("name", "event_name"),
    "result": ("event_name", "project_or_team", "placement_type", "rank", "category"),
}


def _dedupe_key(kind: str, payload: dict) -> str:
    return "|".join(
        " ".join(str(payload.get(f) or "").casefold().split()) for f in _KEY_FIELDS[kind]
    )


def _facts(payload: dict) -> dict:
    """A candidate's claims, without the quote and bookkeeping that vary between pages."""
    ignored = ("evidence_excerpt", "also_seen_in", "variants", "source_id")
    return {k: v for k, v in payload.items() if k not in ignored}


def due_for_refresh(db: Session, stale_days: int, limit: int) -> list[Source]:
    """Retrievable pages not checked recently: the most authoritative and oldest first."""
    cutoff = datetime.now(UTC) - timedelta(days=stale_days)
    rank = case(
        {a: n for n, a in enumerate(SourceAuthority)},
        value=Source.authority,
        else_=len(SourceAuthority),
    )
    stmt = (
        select(Source)
        .where(
            Source.platform.not_in(RESTRICTED_PLATFORMS),
            or_(Source.last_checked_at.is_(None), Source.last_checked_at < cutoff),
        )
        .order_by(rank, Source.last_checked_at.asc().nulls_first(), Source.collected_at)
        .limit(limit)
    )
    return list(db.scalars(stmt))


def store_candidates(db: Session, source: Source, extraction: Extraction, job_id=None) -> dict:
    """Queue items for review. A repeat sighting is noted on the existing candidate, and a
    rejected candidate stays rejected instead of being rediscovered."""
    created = repeated = 0
    for field, kind in _KINDS.items():
        for item in getattr(extraction, field):
            payload = item.model_dump(mode="json")
            key = _dedupe_key(kind, payload)
            existing = db.scalar(
                select(Candidate).where(Candidate.kind == kind, Candidate.dedupe_key == key)
            )
            if existing:
                seen = existing.payload.get("also_seen_in", [])
                if existing.source_id != source.id and str(source.id) not in seen:
                    existing.payload = {
                        **existing.payload,
                        "also_seen_in": [*seen, str(source.id)],
                    }
                # Keep what a later or different page says, so a correction isn't lost.
                told = _facts(payload)
                variants = existing.payload.get("variants", [])
                if told != _facts(existing.payload) and all(told != _facts(v) for v in variants):
                    variant = {**payload, "source_id": str(source.id)}
                    existing.payload = {**existing.payload, "variants": [*variants, variant]}
                repeated += 1
                continue
            db.add(
                Candidate(
                    kind=kind,
                    dedupe_key=key,
                    payload=payload,
                    source_id=source.id,
                    job_id=job_id,
                    state=CandidateState.PENDING,
                )
            )
            db.flush()
            created += 1
    return {"created": created, "already_known": repeated}


def extract_source(db: Session, extractor, source_id, job_id=None) -> dict:
    source = db.scalar(select(Source).where(Source.id == source_id))
    if source is None or not source.content_text:
        raise ProviderError("That source has no retrieved text to extract from")
    extraction, dropped = extractor.extract(source.content_text, source.canonical_url)
    return {
        "source_id": str(source.id),
        "ungrounded_dropped": dropped,
        **store_candidates(db, source, extraction, job_id),
    }
