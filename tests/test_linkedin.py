from datetime import date

from app.core.config import Settings
from app.discovery import query_generator
from app.discovery.base import DiscoveredItem
from app.models import Source
from app.services import ingestion, jobs

POST = "https://www.linkedin.com/posts/someone_win-activity-7439596676735995904-dHJN"


class _Search:
    name = "tavily"

    def search(self, query, limit=10, domains=None):
        assert domains == ["linkedin.com"]
        return [
            DiscoveredItem(url=POST, title="We won", snippet="We won a hackathon #LagosHacks"),
            DiscoveredItem(url=POST + "x", title="Hiring", snippet="We are hiring"),
            DiscoveredItem(
                url="https://example.com/hackathon", title=None, snippet="hackathon winners"
            ),
        ]


class _Providers(jobs.Providers):
    def web_search(self):
        return _Search()


class _Extractor:
    def extract(self, text, url):
        self.text = text
        raise RuntimeError("seen enough")


def test_linkedin_posts_are_found_dated_and_read_from_the_excerpt(db):
    job = jobs.create(db, "search_linkedin", {"max_queries": 2, "follow": True})
    summary, follow = jobs._execute(db, job, _Providers(Settings()))
    (source,) = db.query(Source).all()
    assert source.published_at == date(2026, 3, 17) and source.content_text is None
    assert summary["new_sources"] == 1 and follow == [
        ("extract_source", {"source_id": str(source.id)})
    ]
    extractor = _Extractor()
    try:
        ingestion.extract_source(db, extractor, source.id)
    except RuntimeError:
        pass
    assert extractor.text.startswith("Posted on 2026-03-17.") and "We won a" in extractor.text


def test_tags_in_stored_posts_are_searched_for(db):
    jobs._execute(
        db, jobs.create(db, "search_linkedin", {"max_queries": 1}), _Providers(Settings())
    )
    assert ingestion.mentioned_tags(db, 5) == ["#LagosHacks"]
    assert "#LagosHacks -is:retweet" in query_generator.x_queries(tags=["#LagosHacks"])
    assert "#Hackaholics" in query_generator.series_tags()
