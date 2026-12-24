import httpx
import pytest

from app.core.config import Settings
from app.discovery.base import ProviderError
from app.discovery.compliance import ComplianceAdapter
from app.discovery.teapawt import TeapawtAdapter
from app.models import Candidate, Project, Result, Source
from app.research.promote import promote
from app.services import jobs

from .test_promote import event, sighting, win

POST = "https://x.com/i/status/111"
NEWS = "https://news.example.com/story"


def client(answer) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(answer))


def x_says(*gone: str, status: str = "complete"):
    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "POST":
            return httpx.Response(200, json={"data": {"id": "9", "upload_url": "https://up.test"}})
        if request.method == "PUT":
            assert "authorization" not in request.headers
            return httpx.Response(200)
        if url == "https://down.test":
            return httpx.Response(
                200, text="".join(f'{{"id":"{i}","action":"delete"}}\n' for i in gone)
            )
        data = {"status": status, "download_url": "https://down.test"}
        return httpx.Response(200, json={"data": data})

    return ComplianceAdapter("token", client(answer))


def teapawt(answer) -> TeapawtAdapter:
    return TeapawtAdapter("tpk_test", client=client(answer), pause=0)


class _Providers(jobs.Providers):
    def __init__(self, compliance, fallback=None):
        super().__init__(Settings())
        self._compliance, self._fallback = compliance, fallback

    def compliance(self):
        if self._compliance is None:
            raise ProviderError("X is down")
        return self._compliance

    def teapawt(self):
        return self._fallback


def run(db, providers) -> dict:
    job = jobs.create(db, "remove_deleted", {})
    summary, _ = jobs._execute(db, job, providers)
    job.status, job.result_summary, job.finished_at = "succeeded", summary, job.created_at
    db.flush()
    return summary


def published(db, *urls):
    for url in urls:
        sighting(db, url, events=[event("Test Hackathon", 2026)],
                 results=[win("Test Hackathon", "Gone Team")])  # fmt: skip
    promote(db)


def test_a_deleted_post_takes_what_rested_only_on_it(db):
    published(db, POST)
    first = run(db, _Providers(x_says("111")))
    assert first["pending"] == "9" and first["posts_removed"] == 0
    second = run(db, _Providers(x_says("111")))
    assert second["posts_removed"] == 1
    assert not db.query(Project).count() and not db.query(Result).count()
    assert not db.query(Candidate).count()
    source = db.query(Source).filter_by(canonical_url=POST).one()
    assert source.retrieval_status == "removed" and source.title is None


def test_what_another_source_also_saw_stays_published(db):
    published(db, POST, NEWS)
    run(db, _Providers(x_says("111")))
    run(db, _Providers(x_says("111")))
    (project,) = db.query(Project).all()
    assert project.review_state == "approved"


def test_the_fallback_removes_only_what_it_says_is_gone(db):
    published(db, POST)
    down = _Providers(
        None, teapawt(lambda r: httpx.Response(503, json={"errors": [{"code": "unavailable"}]}))
    )
    with pytest.raises(ProviderError):
        run(db, down)
    gone = teapawt(lambda r: httpx.Response(404, json={"errors": [{"code": "not_found"}]}))
    summary = run(db, _Providers(None, gone))
    assert (summary["checked_by"], summary["posts_removed"]) == ("teapawt", 1)
