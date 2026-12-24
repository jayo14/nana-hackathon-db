"""One small real call to each dependency, to run before paying for a crawl.

Usage: python -m app.smoke     (spends one search, one page retrieval and one short model call)
"""

import redis
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import get_sessionmaker
from app.services.jobs import Providers

PAGE = "Demo Hackathon 2025 in Lagos, Nigeria. Team Ada won first place with a project called Demo."


def main() -> None:
    settings = get_settings()
    providers = Providers(settings)

    def database():
        with get_sessionmaker()() as db:
            return f"{db.scalar(text('SELECT count(*) FROM hackathons'))} hackathons"

    def extraction():
        found, _ = providers.extractor().extract(PAGE, "https://example.com/demo")
        if not found.results:
            raise RuntimeError("the model returned no result from a page that states one")
        return f"{settings.extraction_model} returned {len(found.results)} result(s)"

    checks = {
        "database": database,
        "redis": lambda: redis.from_url(settings.redis_url).ping() and "reachable",
        "github": lambda: f"{len(providers.github().search('hackathon Nigeria', 1))} result(s)",
        "tavily": lambda: f"{len(providers.web_search().search('Nigeria hackathon', 1))} result(s)",
        "x": lambda: (
            f"{len(providers.x().page({'query': 'hackathon Lagos', 'max_results': 10})[0])} posts"
        ),
        "firecrawl": lambda: f"{len(providers.crawler().fetch('https://example.com').text)} chars",
        "anthropic": extraction,
    }
    failed = 0
    for name, check in checks.items():
        try:
            print(f"ok    {name}: {check()}")
        except Exception as exc:  # report every dependency, not only the first that fails
            failed += 1
            print(f"FAIL  {name}: {type(exc).__name__}: {str(exc)[:300]}")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
