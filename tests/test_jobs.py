from sqlalchemy.orm import sessionmaker

from app.api.v1.research import get_dispatcher
from app.discovery.base import DiscoveredItem, Page, ProviderError
from app.main import app
from app.models import ResearchJob, Source
from app.models.enums import JobStatus
from app.services import jobs


class FakeProviders:
    def __init__(self, error: ProviderError | None = None):
        self.error = error

    def web_search(self):
        return self

    crawler = web_search
    name = "fake"

    def search(self, query, limit):
        if self.error:
            raise self.error
        return [
            DiscoveredItem("https://news.ng/a", "A", None),
            DiscoveredItem("https://linkedin.com/posts/b", "B", None),
        ]

    def fetch(self, url):
        return Page(url, "A", "page text")


def queue(engine, kind, params):
    maker = sessionmaker(engine, expire_on_commit=False)
    with maker.begin() as db:
        return maker, jobs.create(db, kind, params).id


def test_discovery_follows_up_on_retrievable_sources_only(db, engine):
    maker, job_id = queue(engine, "discover_events", {"queries": ["q"], "follow": True})
    sent: list = []
    status = jobs.run(maker, job_id, FakeProviders(), lambda i, p: sent.append(i))
    assert status == JobStatus.SUCCEEDED and len(sent) == 1
    child = db.get(ResearchJob, sent[0])
    assert child.kind == "crawl_source"
    assert "news.ng" in db.get(Source, child.params["source_id"]).canonical_url
    assert jobs.past_yields(db) == {"q": 2}


def test_retries_are_bounded_then_the_job_is_dead(db, engine):
    maker, job_id = queue(engine, "discover_events", {"queries": ["q"]})
    providers = FakeProviders(ProviderError("rate limited", retryable=True))
    statuses = [jobs.run(maker, job_id, providers) for _ in range(jobs.MAX_ATTEMPTS)]
    assert statuses[:-1] == [JobStatus.RETRYING] * 3 and statuses[-1] == JobStatus.FAILED
    assert "rate limited" in db.get(ResearchJob, job_id).error


def test_job_api_validates_and_reports_a_dead_queue(api):
    def broken(job_id, priority):
        raise ConnectionError

    app.dependency_overrides[get_dispatcher] = lambda: broken
    api.post("/research/jobs", {"kind": "crawl_source", "params": {}}, expect=422)
    job = api.post("/research/jobs", {"kind": "discover_events"}, "researcher")
    assert job["status"] == "failed" and "queue" in job["error"]
    app.dependency_overrides[get_dispatcher] = lambda: lambda i, p: None
    assert api.post(f"/research/jobs/{job['id']}/retry", {})["status"] == "queued"
