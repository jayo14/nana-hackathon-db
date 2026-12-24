# Nigerian Hackathon Intelligence (NHI)

An API-first research database of hackathons connected to Nigeria: events, editions, hosts,
judges, teams, projects, results and prizes, each backed by sources.

It collects on a schedule, Lagos first, and publishes what it finds marked `unverified`.

**Status: v0.3.** Ready to deploy. It ships with a 10-event reference set
([pilot report](docs/pilot-report.md)); the provider pipeline has not yet run with real keys.

## Run with Docker

```bash
cp .env.example .env     # set POSTGRES_PASSWORD and NHI_API_KEYS
docker compose up --build
```

The API listens on `127.0.0.1:8000`; interactive docs are at `/docs`.

## Run locally

Needs Python 3.12+, PostgreSQL 16 (with `pg_trgm`), Redis and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
set -a; source .env; set +a
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
uv run celery -A app.workers.celery_app worker --loglevel=info   # second terminal
uv run celery -A app.workers.celery_app beat                     # scheduled discovery
```

## Configuration

| Variable | Needed for |
|---|---|
| `NHI_API_KEYS` | Everything. With none set, every request is refused. |
| `NHI_TAVILY_API_KEY` | Web discovery |
| `NHI_FIRECRAWL_API_KEY` | Page retrieval |
| `ANTHROPIC_API_KEY` | Extraction |
| `NHI_X_BEARER_TOKEN` | X posts, through the official API |
| `NHI_GITHUB_TOKEN` | Optional; raises GitHub rate limits |

Scheduled jobs spend provider credits once those keys are set. Run `beat` only when you want that.

## Tests

The tests use a real PostgreSQL database and **drop its `public` schema** on each run.

```bash
createdb nhi_test   # or set NHI_TEST_DATABASE_URL
uv run pytest
uv run ruff check .
```

## Documentation

- [Deploying to Render](docs/deployment.md)
- [Using it from Nana](docs/nana-integration.md)
- [Architecture and blueprint](docs/architecture.md)
- [Database schema](docs/database-schema.md)
- [API reference](docs/api-reference.md)
- [Data quality rules](docs/data-quality.md)
- [Research policy](docs/research-policy.md)
