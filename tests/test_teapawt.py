from datetime import date

import httpx

from app.core.config import Settings
from app.discovery.base import ProviderError
from app.discovery.teapawt import TeapawtScraper
from app.models import Source
from app.services import ingestion, jobs


def item(post_id: int, day: str, text: str, pinned: bool = False) -> str:
    pin = '<div class="pinned"><span>Pinned</span></div>' if pinned else ""
    return f"""<div class="timeline-item author-org">
<a class="tweet-link" href="/org/status/{post_id}#m"></a><div class="tweet-body">{pin}
<span class="tweet-date"><a href="/x" title="{day} · 11:00 AM UTC">3h</a></span>
<div class="tweet-content media-body">{text}</div>
<div class="quote"><div class="tweet-content">quoted words</div></div></div></div>"""


def page(*items: str, cursor: str | None = None) -> str:
    more = f'<div class="show-more"><a href="/org?cursor={cursor}">Load more</a></div>'
    return f'<div class="timeline">{"".join(items)}{more if cursor else ""}</div>'


PAGES = {
    None: page(
        item(30, "May 2, 2026", "Hackathon <a href='/w'>@winners</a> announced in Lagos"),
        item(29, "May 1, 2026", "Our new savings account"),
        cursor="a%3A1",
    ),
    "a:1": page(item(10, "Mar 3, 2025", "Hackathon day one in Lagos")),
}


def scraper(seen: list) -> TeapawtScraper:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, text=PAGES[request.url.params.get("cursor")])

    return TeapawtScraper(client=httpx.Client(transport=httpx.MockTransport(answer)), pause=0)


def test_reads_a_timeline_page():
    posts, cursor = scraper([]).timeline("org")
    (first, pinned), _ = posts
    assert (first.id, first.posted, pinned) == ("30", date(2026, 5, 2), False)
    assert first.text == "Hackathon @winners announced in Lagos" and cursor == "a:1"


class _Providers(jobs.Providers):
    def __init__(self, seen):
        super().__init__(Settings(watch_accounts=["org"], x_bearer_token=""))
        self.seen = seen

    def teapawt(self):
        return scraper(self.seen)


def run(db, seen) -> tuple[dict, list]:
    job = jobs.create(db, "search_x", {})
    summary, follow = jobs._execute(db, job, _Providers(seen))
    job.status, job.result_summary, job.finished_at = "succeeded", summary, job.created_at
    db.flush()
    return summary, follow


def test_without_x_the_watched_timelines_are_read_and_only_hackathon_posts_kept(db):
    seen: list = []
    summary, follow = run(db, seen)
    assert "NHI_X_BEARER_TOKEN" in summary["x_error"]
    assert (summary["posts_read"], summary["pages_read"], len(follow)) == (2, 2, 2)
    assert db.query(Source).count() == 2
    assert summary["account_cursors"]["org"] == {"newest": "30", "pending": []}
    again, follow = run(db, seen)
    assert again["pages_read"] == 1 and not follow
    assert not any("search" in path for path in seen)


def test_search_is_never_asked_for():
    seen: list = []
    try:
        scraper(seen).timeline("search")
    except ProviderError:
        pass
    assert not seen


def test_a_backfill_cut_short_carries_on_where_it_stopped(db):
    walked: list = []
    first = ingestion._read_timeline(scraper(walked), "org", {}, 1, date(2020, 1, 1))
    assert first[1] == {"newest": "30", "pending": [["a:1", None]]}
    second = ingestion._read_timeline(scraper(walked), "org", first[1], 5, date(2020, 1, 1))
    assert [p.id for p in second[0]] == ["30", "29", "10"] and second[1]["pending"] == []
