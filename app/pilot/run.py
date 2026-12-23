"""Run the pipeline against the pilot events and score it.

  python -m app.pilot.run            Tavily, Firecrawl and Claude (all three keys needed)
  python -m app.pilot.run --github   GitHub repository search only (no key needed)

The reference set is never loaded into this database, so the pipeline can't see the answers.
"""

import argparse
import json
import os
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_sessionmaker
from app.discovery.base import ProviderError
from app.discovery.firecrawl import FirecrawlAdapter
from app.discovery.github import GitHubAdapter
from app.discovery.query_generator import event_queries
from app.discovery.tavily import TavilyAdapter
from app.extraction.extractor import ClaudeExtractor
from app.models import Candidate, Source
from app.pilot.compare import compare, norm
from app.pilot.dataset import load_events
from app.services import ingestion


def run_full(db: Session, events: list[dict], queries_per_event: int, limit: int) -> dict:
    settings = get_settings()
    search = TavilyAdapter(settings.tavily_api_key)
    crawler = FirecrawlAdapter(settings.firecrawl_api_key)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise ProviderError("ANTHROPIC_API_KEY is not set")
    extractor = ClaudeExtractor(settings.extraction_model)
    calls: Counter = Counter()
    failures: list[dict] = []
    for event in events:
        queries = event_queries(event["hackathon"]["name"])[:queries_per_event]
        calls["search"] += len(queries)
        found = ingestion.run_discovery(db, search, queries, limit)
        for source_id in found["new_source_ids"]:
            step = "crawl"
            try:
                calls[step] += 1
                ingestion.crawl_source(db, crawler, source_id)
                step = "extract"
                calls[step] += 1
                outcome = ingestion.extract_source(db, extractor, source_id)
                calls["ungrounded_dropped"] += outcome["ungrounded_dropped"]
            except ProviderError as exc:
                failures.append({"source": source_id, "step": step, "error": str(exc)})
        db.commit()
    rows = [(c.kind, c.payload) for c in db.scalars(select(Candidate))]
    return {"calls": calls, "failures": failures, "scores": compare(events, rows)}


def run_github(db: Session, events: list[dict], limit: int) -> dict:
    """How many known entrants a bare repository search surfaces, per event."""
    search = GitHubAdapter(get_settings().github_token)
    report = {}
    for event in events:
        name = event["hackathon"]["name"]
        found = ingestion.run_discovery(db, search, [name], limit)
        sources = [db.get(Source, i) for i in found["new_source_ids"]]
        texts = [norm(f"{s.url} {s.title} {s.excerpt}") for s in sources]
        entrants = [
            {norm(entry[k]) for k in ("team", "project") if k in entry}
            for edition in event["editions"]
            for entry in edition["entries"]
        ]
        # Very short names ("Cor", "Seek") match inside unrelated words.
        matched = [n for n in entrants if any(len(x) > 4 and x in t for x in n for t in texts)]
        report[event["id"]] = {
            "repositories": [s.url for s in sources],
            "reference_entrants": len(entrants),
            "entrants_matched": [sorted(n) for n in matched],
            "errors": found["errors"],
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github", action="store_true")
    parser.add_argument("--queries", type=int, default=4, help="search queries per event")
    parser.add_argument("--limit", type=int, default=10, help="results per query")
    args = parser.parse_args()
    events = load_events()
    with get_sessionmaker()() as db:
        try:
            if args.github:
                report = run_github(db, events, args.limit)
            else:
                report = run_full(db, events, args.queries, args.limit)
        except ProviderError as exc:
            parser.exit(1, f"Cannot run: {exc}\n")
        db.commit()
    print(json.dumps(report, indent=1, default=str))


if __name__ == "__main__":
    main()
