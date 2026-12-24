from datetime import date

import httpx

from app.core.config import Settings
from app.discovery import query_generator
from app.discovery.teapawt import TeapawtAdapter
from app.discovery.x import XAdapter, collect
from app.models import ResearchJob, Source
from app.services import jobs

SINCE = date(2020, 1, 1)


def archive(pages: list[dict], seen: list | None = None) -> XAdapter:
    def answer(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(dict(request.url.params))
        return httpx.Response(200, json=pages.pop(0) if pages else {})

    return XAdapter("token", httpx.Client(transport=httpx.MockTransport(answer)), pause=0)


def page(*ids, token=None):
    posts = [{"id": i, "text": f"We won in Lagos {i}", "created_at": "2026-05-02T10:00:00Z"}
             for i in ids]  # fmt: skip
    meta = {"newest_id": ids[0]} | ({"next_token": token} if token else {})
    return {"data": posts, "meta": meta}


def test_the_cap_holds_and_the_next_run_resumes(monkeypatch):
    seen: list = []
    first = [page(*[str(100 - i) for i in range(10)], token="older")]
    posts, cursor = collect(archive(first, seen), "q", {}, 10, SINCE)
    assert len(posts) == 10 and seen[0]["start_time"].startswith("2020-01-01")
    seen.clear()
    posts, cursor = collect(archive([page("101"), page("50")], seen), "q", cursor, 30, SINCE)
    assert [p.id for p in posts] == ["101", "50"]
    assert seen[0]["since_id"] == "100" and seen[1]["next_token"] == "older"
    assert cursor == {"newest": "101", "pending": []}


class _Providers(jobs.Providers):
    def __init__(self, adapter):
        super().__init__(Settings(x_max_posts_per_run=20))
        self.adapter = adapter

    def post_search(self):
        return [self.adapter]


def test_posts_are_stored_with_their_date_and_queued_for_extraction(db):
    job = jobs.create(db, "search_x", {"queries": ["hackathon Lagos"]})
    summary, follow = jobs._execute(db, job, _Providers(archive([page("7", "6")])))
    assert summary["posts_read"] == 2 and len(follow) == 2
    source = db.query(Source).filter_by(canonical_url="https://x.com/i/status/7").one()
    assert source.published_at == date(2026, 5, 2)
    assert "We won in Lagos 7" in source.content_text
    assert db.get(ResearchJob, job.id).params["follow"] is True


def test_queries_put_lagos_and_recurring_series_first():
    queries = query_generator.generate(limit=12, years=[2026, 2025])
    assert sum("Lagos" in q for q in queries) >= 4
    assert any('"Hackaholics"' in q for q in queries)
    assert all(len(q) <= 512 for q in query_generator.x_queries(["Some Other Hack"] * 3))


def test_the_fallback_is_used_when_x_fails(db):
    def refuse(request):
        return httpx.Response(402, json={"title": "CreditsDepleted"})

    def answer(request):
        assert request.headers["authorization"] == "Bearer tpk_test"
        assert "-filter:retweets" in request.url.params["q"]
        post = {"id": "8", "text": "We won in Lagos", "created_at": "2026-05-02T10:00:00Z"}
        return httpx.Response(200, json={"data": [post], "meta": {}})

    x = XAdapter("token", httpx.Client(transport=httpx.MockTransport(refuse)), pause=0)
    other = TeapawtAdapter(
        "tpk_test", client=httpx.Client(transport=httpx.MockTransport(answer)), pause=0
    )
    providers = _Providers(x)
    providers.post_search = lambda: [x, other]
    job = jobs.create(db, "search_x", {"queries": ["hackathon Lagos -is:retweet"]})
    summary, follow = jobs._execute(db, job, providers)
    assert summary["posts_by_provider"] == {"teapawt": 1} and len(follow) == 1
    assert summary["errors"][0]["provider"] == "x"
    assert summary["cursors"]["hackathon Lagos -is:retweet"]["teapawt"]["newest"] == "8"
