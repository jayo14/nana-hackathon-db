from sqlalchemy import func, select

from app.models import Edition, Person, Project
from app.models.enums import ReviewState
from app.pilot.loader import load
from app.pilot.publish import publish
from tests.test_pilot_loader import _public_copy


def test_published_reference_records_reach_the_reader_api(api, db, tmp_path):
    load(db, _public_copy(tmp_path))
    db.commit()
    nothing = api.client.post(
        "/api/v1/intelligence/search",
        headers={"X-API-Key": "k-reader"},
        json={"query": "Capriko"},
    ).json()
    assert nothing["items"] == []

    report = publish(db, "reviewer")
    db.commit()

    assert report["published"]["hackathon"] == 10 and report["published"]["result"] > 30
    assert report["held_back"]["possible_duplicate"] >= 1
    found = api.post("/intelligence/search", {"query": "Capriko"}, "reader")["items"]
    assert found[0]["project"]["name"] == "Capriko" and found[0]["sources"]
    published = Person.review_state == ReviewState.APPROVED
    assert db.scalar(select(func.count()).select_from(Person).where(published)) == 0
    disputed = db.scalars(select(Edition).where(Edition.year == 2024)).all()
    assert all(e.participant_count != 98 for e in disputed)
    assert db.scalar(select(Project).where(Project.name == "Capriko")).verification_status


def test_publishing_twice_changes_nothing(db, tmp_path):
    load(db, _public_copy(tmp_path))
    publish(db, "reviewer")
    assert publish(db, "reviewer")["published"] == {}
