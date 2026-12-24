from app.pilot.loader import load
from app.research.seed import seed


def test_the_seed_publishes_once_and_joins_existing_editions(api, db):
    load(db)
    first = seed(db)
    db.commit()
    assert not first["waiting"]
    assert seed(db)["published"] == {}
    hackaholics = api.get("/intelligence/hackathons", name="Hackaholics", limit=20)["items"]
    assert [i["edition"]["label"] for i in hackaholics][:2] == ["7.0", "6.0"]
    assert len(api.get("/intelligence/hackathons", name="Cavista")["items"]) == 3
    assert api.get("/intelligence/hackathons", name="Zecathon", year=2025)["meta"]["total"] == 1
