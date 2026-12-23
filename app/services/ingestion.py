"""Run discovery and retrieval. Results become sources, never canonical records."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.discovery.base import CrawlAdapter, ProviderError, SearchAdapter
from app.discovery.urls import platform_of
from app.models import Source
from app.models.enums import SourceAuthority
from app.services import evidence

# Self-publishing hosts: a page there is one person's account, not independent reporting.
_PERSONAL_HOSTS = {"medium.com", "substack.com", "dev.to", "hashnode.dev", "blogspot.com"}


def authority_after_retrieval(source: Source) -> SourceAuthority:
    if source.platform == "github":
        return SourceAuthority.REPOSITORY
    if source.platform != "web" or source.publisher_domain in _PERSONAL_HOSTS:
        return SourceAuthority.PERSONAL
    return SourceAuthority.INDEPENDENT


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
    source.title = source.title or page.title
    source.content_text = page.text
    source.retrieval_status = "fetched"
    if source.authority == SourceAuthority.SEARCH_RESULT:
        source.authority = authority_after_retrieval(source)
    db.flush()
    return {"provider": adapter.name, "source_id": str(source.id), "characters": len(page.text)}
