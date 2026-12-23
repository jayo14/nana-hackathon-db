# Architecture and implementation blueprint

NHI is an evidence-driven research system that uses search, crawling and AI. It is not a
scraper writing into a database. One FastAPI application, Celery workers on the same code,
PostgreSQL and Redis.

## Data flow

```
search / GitHub ──► sources ──► crawl ──► extract ──► candidates
                                                          │  a person creates records
                                                          ▼
                      records (candidate) + claims + evidence
                                                          │  a reviewer assesses, approves
                                                          ▼
                        records (approved) ──► read API ──► Nana
```

Nothing automated crosses from `candidates` into canonical records.

## Modules

| Path | Responsibility |
|---|---|
| `app/models` | Relational schema |
| `app/services/evidence.py` | Sources, claims, verification rules, conflicts |
| `app/services/records.py` | Creating and correcting records with provenance |
| `app/services/resolution.py` | Identifiers, duplicate flags, reversible merges |
| `app/services/review.py` | What gets published |
| `app/services/ingestion.py` | Discovery, retrieval, candidate storage |
| `app/services/jobs.py` | Job execution, retries, history |
| `app/services/{search,intelligence,quality}.py` | Read-side analysis |
| `app/discovery` | Provider adapters and query generation |
| `app/extraction` | Model call and output schema |
| `app/api/v1` | HTTP surface |

Swapping a search or crawl provider means writing one adapter (`app/discovery/base.py`) and
changing one method in `jobs.Providers`.

## Choices made while building

- **Flatter layout than the proposal.** Layers instead of a five-file folder per entity; one
  generic set of record routes serves all fifteen record types.
- **`technologies` and `domains` are array columns** on `projects`, not separate tables.
- **Person roles are derived** from team memberships and judging assignments.
- **Jobs live in one `research_jobs` table**, which also serves as the research-run history.
- **Search is PostgreSQL full-text** at query time. pgvector waits until there is enough data
  to tell whether keyword search falls short, and an embedding provider is chosen.
- **Tavily and Firecrawl are first adapters, not a verdict.** Benchmark before committing.
- **Extraction uses Claude** (`NHI_EXTRACTION_MODEL`), with structured output validated by
  Pydantic and a check that each quoted excerpt is really on the page.

## Milestones

| | Milestone | State |
|---|---|---|
| M1 | Schema, migrations, record APIs, sources and claims | Built |
| M2 | Candidates, verification, review queue, merge history | Built; no record "split" beyond merge revert |
| M3 | Provider interface, query generator, URL normalisation, runs | Built; usage counted per job, no cost in money |
| M4 | GitHub, crawler, workers, retries | Built; no news or YouTube adapter |
| M5 | Extraction, duplicate detection | Built; accuracy not yet measured |
| M6 | Nigerian data ingestion | **Not started** |
| M7 | Intelligence APIs | Search, recurring winners, competition history. No judge, prize, landscape or opportunity endpoints |
| M8 | Nana integration and monitoring | Read-only role and search endpoint ready; Nana not connected |

## Next: the pilot, before any bulk ingestion

1. Pick 10 known hackathons across regions, sizes and source availability.
2. Research each by hand into a reference set.
3. Run discovery and extraction against the same events.
4. Measure precision and recall for events and projects, winner accuracy, person matching,
   duplicate rate and cost per verified record.
5. Tune queries and prompts, choose the search provider, then set coverage targets.
