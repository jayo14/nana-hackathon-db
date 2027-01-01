import httpx
import pytest

from app.discovery import query_generator
from app.discovery.base import ProviderError
from app.discovery.firecrawl import FirecrawlAdapter
from app.discovery.github import GitHubAdapter
from app.discovery.tavily import TavilyAdapter
from app.discovery.urls import canonical_url, publisher_domain
from app.models import Source
from app.services import ingestion


def client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_url_normalisation():
    assert canonical_url("http://www.Twitter.com/a/status/1?s=20&t=x") == (
        "https://x.com/a/status/1"
    )
    assert canonical_url("https://site.ng/p?t=2&utm_medium=x") == "https://site.ng/p?t=2"
    assert publisher_domain("https://news.unn.edu.ng/x") == "unn.edu.ng"


def test_priority_states_lead_but_others_are_covered():
    years = list(range(2026, 2019, -1))
    queries = query_generator.generate(limit=40, years=years)
    assert queries[0] == '"Lagos" "hackathon" 2026 winners'
    assert any("Abia State" in q for q in queries)
    demoted = query_generator.generate(limit=40, years=years, yields={queries[0]: 0})
    assert demoted[0] != queries[0]


def test_repeat_discovery_does_not_duplicate_sources(db):
    def handler(request):
        results = [{"url": "https://host.ng/e?utm_source=a", "title": "E", "content": "c"}]
        return httpx.Response(200, json={"results": results})

    adapter = TavilyAdapter("key", client(handler))
    first = ingestion.run_discovery(db, adapter, ["q1"])
    again = ingestion.run_discovery(db, adapter, ["q2"])
    assert (first["new_sources"], again["new_sources"]) == (1, 0)
    assert db.query(Source).one().observation_count == 2


def test_one_failed_query_does_not_abort_the_run(db):
    def handler(request):
        if request.url.params["q"].startswith("bad"):
            return httpx.Response(422)
        item = {"html_url": "https://github.com/a/b", "full_name": "a/b"}
        return httpx.Response(200, json={"items": [item]})

    result = ingestion.run_discovery(db, GitHubAdapter(client=client(handler)), ["bad", "good"])
    assert result["new_sources"] == 1 and result["errors"][0]["query"] == "bad"


def test_rate_limits_are_retryable(db):
    adapter = TavilyAdapter("key", client(lambda r: httpx.Response(429)))
    with pytest.raises(ProviderError) as err:
        ingestion.run_discovery(db, adapter, ["q"])
    assert err.value.retryable


def test_crawler_refuses_restricted_platforms():
    def handler(request):
        raise AssertionError("no request should be made")

    with pytest.raises(ProviderError):
        FirecrawlAdapter("key", client(handler)).fetch("https://www.linkedin.com/posts/x")


def test_crawling_upgrades_a_snippet_source(db):
    def handler(request):
        body = {"success": True, "data": {"markdown": "# Results", "metadata": {}}}
        return httpx.Response(200, json=body)

    source = ingestion.evidence.add_source(db, "https://news.ng/a", authority="search_result")
    ingestion.crawl_source(db, FirecrawlAdapter("key", client(handler)), source.id)
    assert source.authority == "independent" and source.content_text == "# Results"
