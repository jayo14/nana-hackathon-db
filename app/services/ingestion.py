"""Run discovery and retrieval. Results become sources, never canonical records."""

import hashlib
import re
from collections import Counter
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from app.discovery.base import CrawlAdapter, ProviderError, SearchAdapter
from app.discovery.teapawt import TeapawtScraper
from app.discovery.urls import RESTRICTED_PLATFORMS, canonical_url, platform_of
from app.discovery.x import PAGE_MIN, XAdapter, collect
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
    adapter: XAdapter,
    queries: list[str],
    *,
    cursors: dict[str, dict],
    budget: int,
    since: date,
) -> dict:
    """Store each post with the date it was made. The budget is shared between the queries."""
    updated, per_query, errors, wanted, read = {}, {}, [], [], 0
    for index, query in enumerate(queries):
        share = (budget - read) // (len(queries) - index)
        if share < PAGE_MIN:
            share = min(PAGE_MIN, budget - read)
        try:
            posts, updated[query] = collect(adapter, query, cursors.get(query, {}), share, since)
        except ProviderError as exc:
            errors.append({"query": query, "error": str(exc), "retryable": exc.retryable})
            continue
        read += len(posts)
        per_query[query] = len(posts)
        wanted += _store_posts(db, posts)
    if errors and len(errors) == len(queries):
        raise ProviderError(errors[0]["error"], retryable=errors[0]["retryable"])
    return {
        "posts_read": read,
        "posts_by_query": per_query,
        "cursors": updated,
        "errors": errors,
        "source_ids_to_extract": wanted,
    }


# A timeline holds everything an account says, so only posts about hackathons are kept.
_ABOUT = re.compile(r"hackathon|hackaholics|hackfest|zecathon|zura ?hack|demo day", re.IGNORECASE)
_MENTION = re.compile(r"(?<![\w@])@(\w{2,15})")


def mentioned_accounts(db: Session, limit: int) -> list[str]:
    """Accounts that hackathon posts name at least twice, most named first."""
    stmt = select(Source.content_text).where(
        Source.platform == "x", Source.content_text.is_not(None)
    )
    counts = Counter()
    for text in db.scalars(stmt):
        if _ABOUT.search(text):
            counts.update({m.lower() for m in _MENTION.findall(text)})
    return [name for name, seen in counts.most_common() if seen >= 2][:limit]


def _read_timeline(
    scraper: TeapawtScraper, account: str, state: dict, share: int, since: date
) -> tuple[list, dict, int, ProviderError | None]:
    """Up to `share` pages: what is new since last time, then any stretch left unread.

    A stretch is where to carry on from (None is the top) and the post to stop at, if any.
    Returns the posts, the state for next time, the pages read and what stopped the reading.
    """
    newest = state.get("newest")
    left = list(state.get("pending", []))
    if newest:
        left.insert(0, [None, newest])
    elif not left:
        left = [[None, None]]
    posts, pages, failure = [], 0, None
    while left and pages < share and not failure:
        cursor, stop = left[0]
        try:
            found, following = scraper.timeline(account, cursor)
        except ProviderError as exc:
            failure = exc
            break
        pages += 1
        posts += [post for post, _ in found]
        newest = max([post.id for post, _ in found] + [newest or "0"], key=int)
        ordinary = [post for post, pinned in found if not pinned]  # pinned ones are out of order
        if (
            not following
            or any(post.posted < since for post in ordinary)
            or (stop and any(int(post.id) <= int(stop) for post in ordinary))
        ):
            left.pop(0)
        else:
            left[0] = [following, stop]
    # A look at the top that read nothing is asked again next time anyway.
    return posts, {"newest": newest, "pending": [w for w in left if w[0]]}, pages, failure


_TAG = re.compile(r"(?<![\w&])#(\w*(?:hack|zecathon)\w*)", re.IGNORECASE)


def mentioned_tags(db: Session, limit: int) -> list[str]:
    """Hackathon hashtags seen in stored posts, most used first."""
    stmt = select(Source.content_text, Source.excerpt).where(Source.platform.in_(("x", "linkedin")))
    counts, spelled = Counter(), {}
    for content, excerpt in db.execute(stmt):
        for tag in set(_TAG.findall(content or excerpt or "")):
            counts[tag.lower()] += 1
            spelled.setdefault(tag.lower(), tag)
    # "#hackathon" alone matches the whole world.
    return [f"#{spelled[t]}" for t, _ in counts.most_common() if t != "hackathon"][:limit]


_ACTIVITY = re.compile(r"(?:activity|ugcPost|share)[-:](\d{19})")


def _linkedin_date(url: str) -> date | None:
    """A LinkedIn post's ID begins with the millisecond it was made."""
    if not (found := _ACTIVITY.search(url)):
        return None
    return datetime.fromtimestamp((int(found[1]) >> 22) / 1000, UTC).date()


def run_linkedin_search(db: Session, adapter, queries: list[str], limit: int = 20) -> dict:
    """Find LinkedIn posts through a search provider. linkedin.com itself is never requested.

    What is kept, and read, is the excerpt the provider returns.
    """
    per_query, errors, wanted = {}, [], []
    for query in queries:
        try:
            items = adapter.search(query, limit, domains=["linkedin.com"])
        except ProviderError as exc:
            errors.append({"query": query, "error": str(exc), "retryable": exc.retryable})
            continue
        per_query[query] = 0
        for item in items:
            text = f"{item.title or ''}\n{item.snippet or ''}"
            if platform_of(item.url) != "linkedin" or not _ABOUT.search(text):
                continue
            known = db.scalar(
                select(Source.id).where(Source.canonical_url == canonical_url(item.url))
            )
            source = evidence.add_source(
                db,
                item.url,
                authority=SourceAuthority.PERSONAL,
                title=item.title,
                published_at=item.published_at or _linkedin_date(item.url),
                excerpt=(item.snippet or "")[:2000] or None,
            )
            if not known:
                per_query[query] += 1
                if source.excerpt and _REPORTS.search(text):
                    wanted.append(str(source.id))
    if errors and len(errors) == len(queries):
        raise ProviderError(errors[0]["error"], retryable=errors[0]["retryable"])
    return {
        "provider": adapter.name,
        "requests": len(queries),
        "new_sources": sum(per_query.values()),
        "yield_by_query": per_query,
        "errors": errors,
        "source_ids_to_extract": wanted,
    }


def _readable(source: Source) -> str | None:
    """The page's text, or for LinkedIn the search excerpt, which is all there is."""
    if source.content_text:
        return source.content_text
    if source.platform != "linkedin" or not source.excerpt:
        return None
    posted = f"Posted on {source.published_at.isoformat()}.\n" if source.published_at else ""
    return f"{posted}{source.title or ''}\n{source.excerpt}"


def run_timelines(
    db: Session,
    scraper: TeapawtScraper,
    accounts: list[str],
    *,
    cursors: dict[str, dict],
    budget: int,
    since: date,
) -> dict:
    """Read accounts' posts. `budget` is the pages for the whole run, shared between them."""
    updated, per_account, errors, wanted, used = {}, {}, [], [], 0
    for index, account in enumerate(accounts):
        if used >= budget:
            break
        share = max(1, (budget - used) // (len(accounts) - index))
        posts, state, pages, failure = _read_timeline(
            scraper, account, cursors.get(account, {}), share, since
        )
        if failure:
            errors.append(
                {"account": account, "error": str(failure), "retryable": failure.retryable}
            )
        if not pages:
            continue
        used += pages
        updated[account] = state
        kept = [p for p in posts if p.posted >= since and _ABOUT.search(p.text)]
        per_account[account] = len(kept)
        wanted += _store_posts(db, kept)
    if errors and not used:
        raise ProviderError(errors[0]["error"], retryable=errors[0]["retryable"])
    return {
        "pages_read": used,
        "posts_read": sum(per_account.values()),
        "posts_by_account": per_account,
        "account_cursors": updated,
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
    text = _readable(source) if source else None
    if not text:
        raise ProviderError("That source has no retrieved text to extract from")
    extraction, dropped = extractor.extract(text, source.canonical_url)
    return {
        "source_id": str(source.id),
        "ungrounded_dropped": dropped,
        **store_candidates(db, source, extraction, job_id),
    }
