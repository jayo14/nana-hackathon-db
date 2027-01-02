import json
import shutil

from sqlalchemy import func, select

from app.models import RECORD_TYPES, Person
from app.models.enums import ReviewState
from app.pilot.dataset import COLLECTION_DIR, load_events
from app.pilot.loader import load
from app.pilot.publish import publish


def test_every_collected_result_cites_a_source():
    for event in load_events(COLLECTION_DIR):
        keys = set(event["sources"])
        for edition in event["editions"]:
            assert edition["src"] in keys and edition["quote"], edition["label"]
            for entry in edition["entries"]:
                for result in entry["results"]:
                    assert set(result["src"]) <= keys and result["quote"]
                    if prize := result.get("prize"):
                        assert prize["currency"] and set(prize["src"]) <= keys


def test_collection_loads_as_candidates_without_people(db, tmp_path):
    shutil.copytree(COLLECTION_DIR / "events", tmp_path / "events")
    counts = load(db, tmp_path)

    assert counts["hackathon"] == len(list((tmp_path / "events").glob("*.json")))
    assert counts["result"] >= 160
    for model in RECORD_TYPES.values():
        assert set(db.scalars(select(model.review_state))) <= {ReviewState.CANDIDATE}
    assert db.scalar(select(func.count()).select_from(Person)) == 0


def test_global_records_load_as_candidates_without_people(db, tmp_path):
    shutil.copytree(COLLECTION_DIR / "global", tmp_path / "events")
    public = [
        event
        for event in load_events(tmp_path)
        if any("url" in event["sources"][e["src"]] for e in event["editions"])
    ]
    counts = load(db, tmp_path)

    entries = [x for event in public for e in event["editions"] for x in e["entries"]]
    assert public and counts["hackathon"] == len(public)
    assert counts["result"] == sum(len(x["results"]) for x in entries)
    for model in RECORD_TYPES.values():
        assert set(db.scalars(select(model.review_state))) <= {ReviewState.CANDIDATE}
    assert db.scalar(select(func.count()).select_from(Person)) == 0


def test_hackaholics_covers_every_edition_from_the_first():
    event = json.loads((COLLECTION_DIR / "events" / "hackaholics.json").read_text())
    labels = [e["label"] for e in event["editions"]]
    assert labels == ["1.0", "2.0", "3.0", "4.0", "5.0", "6.0", "7.0"]


def test_published_hackaholics_lists_newest_first(api, db, tmp_path):
    shutil.copytree(COLLECTION_DIR / "events", tmp_path / "events")
    load(db, tmp_path)
    publish(db, "reviewer")
    db.commit()
    items = api.get("/intelligence/hackathons", name="Hackaholics", limit=20)["items"]
    assert [i["edition"]["label"] for i in items][:2] == ["7.0", "6.0"]


def test_zecathon_covers_every_edition_from_2019():
    event = json.loads((COLLECTION_DIR / "events" / "zenith-zecathon.json").read_text())
    assert [(e["label"], e["year"]) for e in event["editions"]] == [
        ("1.0", 2019),
        ("2.0", 2022),
        ("3.0", 2023),
        ("4.0", 2024),
        ("5.0", 2025),
        ("6.0", 2026),
    ]
