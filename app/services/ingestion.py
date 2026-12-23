"""Run discovery and retrieval. Results become sources, never canonical records."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.discovery.base import CrawlAdapter, ProviderError, SearchAdapter
from app.discovery.urls import platform_of
from app.extraction.schemas import Extraction
from app.models import Candidate, Source
from app.models.enums import CandidateState, SourceAuthority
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
