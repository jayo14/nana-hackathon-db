from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.config import Settings
from app.extraction.schemas import Extraction, ResultCandidate
from app.models import Candidate, ResearchJob, Source
from app.models.enums import JobStatus, SourceAuthority
from app.services import evidence, ingestion, jobs
from app.workers.celery_app import beat_schedule
from tests.test_jobs import FakeProviders, queue


def add(db, url):
    return evidence.add_source(db, url, authority=SourceAuthority.OFFICIAL)


def run(db, engine, kind, params):
    maker, job_id = queue(engine, kind, params)
    sent: list = []
    assert jobs.run(maker, job_id, FakeProviders(), lambda i, p: sent.append(i)) == "succeeded"
    db.expire_all()
    return [db.get(ResearchJob, i) for i in sent]


def test_stale_pages_are_queued_once_and_restricted_ones_never(db, engine):
    old = add(db, "https://organiser.ng/results")
    old.last_checked_at = datetime.now(UTC) - timedelta(days=30)
    fresh = add(db, "https://organiser.ng/about")
    fresh.last_checked_at = datetime.now(UTC)
    add(db, "https://linkedin.com/posts/x")
    db.commit()

    queued = run(db, engine, "refresh_sources", {})

    assert [j.params["source_id"] for j in queued] == [str(old.id)]
    assert run(db, engine, "refresh_sources", {}) == []


def test_only_a_changed_page_is_extracted_again(db, engine):
    source = add(db, "https://organiser.ng/results")
    db.commit()
    params = {"source_id": str(source.id), "follow": True}

    assert [j.kind for j in run(db, engine, "crawl_source", params)] == ["extract_source"]
    assert run(db, engine, "crawl_source", params) == []
    assert db.get(Source, source.id).last_checked_at


def test_a_changed_prize_is_kept_beside_the_first_reading(db):
    source = add(db, "https://organiser.ng/results")

    def reading(amount):
        result = ResultCandidate(
            event_name="Demo",
            project_or_team="Ada",
            placement_type="overall",
            rank=1,
            prize_amount=amount,
            evidence_excerpt=f"wins {amount}",
        )
        return ingestion.store_candidates(db, source, Extraction(results=[result]))

    reading(100)
    reading(100)
    reading(200)

    payload = db.scalars(select(Candidate)).one().payload
    assert payload["prize_amount"] == 100
    assert [v["prize_amount"] for v in payload["variants"]] == [200]


def test_a_job_abandoned_by_its_worker_can_run_again(db, engine):
    maker, job_id = queue(engine, "refresh_sources", {})
    with maker.begin() as session:
        job = session.get(ResearchJob, job_id)
        job.status, job.started_at = JobStatus.RUNNING, datetime.now(UTC)
    assert jobs.run(maker, job_id, FakeProviders()) == JobStatus.RUNNING
    with maker.begin() as session:
        session.get(ResearchJob, job_id).started_at = datetime.now(UTC) - timedelta(hours=1)
    assert jobs.run(maker, job_id, FakeProviders()) == JobStatus.SUCCEEDED


def test_the_schedule_follows_links_and_can_be_switched_off():
    schedule = beat_schedule(Settings())
    assert schedule["github-discovery"]["args"][1]["follow"]
    assert "source-refresh" in schedule
    assert beat_schedule(Settings(schedule_enabled=False)) == {}
