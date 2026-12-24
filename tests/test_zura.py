import json

import pytest

from app.pilot.loader import load
from app.pilot.publish import publish
from app.pilot.zura import keep_rows_apart, parse

BLOCK = """{n:03d}. {n}.


     ### {name}



     {pitch}

     {team} · Solo · Social impact
     [Demo ↗]({demo}) [Code ↗]({code})
"""


def page(total=2):
    blocks = BLOCK.format(
        n=1, name="ClinicQ", pitch="Clinic queues by SMS.", team="Ada's team",
        code="https://github.com/example/clinicq", demo="https://clinicq.example.com/",
    ) + BLOCK.format(
        n=2, name="FarmPrice", pitch="Market prices for farmers.", team="Ada's team",
        code="https://private/", demo="https://farm.example.com/",
    )  # fmt: skip
    return f"Dates7 Dec – 20 Dec 2026\n\n{total}projects\n\n{blocks}"


def test_every_listed_project_is_read():
    first, second = parse(page())["editions"][0]["entries"]
    assert first["project"] == "ClinicQ" and first["results"][0]["prize"]["amount"] == 500
    assert first["team"] != second["team"]
    assert first["repository"] and "repository" not in second


def test_a_partial_read_is_refused():
    with pytest.raises(ValueError):
        parse(page(total=3))


def test_imported_results_are_searchable_once_published(api, db, tmp_path):
    (tmp_path / "events").mkdir()
    (tmp_path / "events" / "zura.json").write_text(json.dumps(parse(page())))
    load(db, tmp_path)
    publish(db, "reviewer")
    db.commit()
    found = api.post("/intelligence/search", {"query": "farmers"}, "reader")["items"]
    assert found[0]["project"]["name"] == "FarmPrice"


def test_one_address_for_code_and_demo_loads(db, tmp_path):
    same = page().replace("https://clinicq.example.com/", "https://github.com/example/clinicq")
    (tmp_path / "events").mkdir()
    (tmp_path / "events" / "zura.json").write_text(json.dumps(parse(same)))
    assert load(db, tmp_path)["project_artifact"] == 2


def test_look_alike_rows_of_the_ranking_are_all_published(db, tmp_path):
    (tmp_path / "events").mkdir()
    (tmp_path / "events" / "zura.json").write_text(json.dumps(parse(page())))
    load(db, tmp_path)
    assert keep_rows_apart(db) >= 1  # "Ada's team (rank 1)" and "(rank 2)"
    assert publish(db, "reviewer")["published"]["submission"] == 2
