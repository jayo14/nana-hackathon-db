from tests.helpers import edition, publish


def test_a_team_can_win_before_its_project_is_known(api):
    source = api.source("https://organiser.example/results")
    held = edition(api, source)
    team = publish(api, "team", {"name": "Team Nibble"}, source)
    entry = publish(api, "submission", {"edition_id": held["id"], "team_id": team["id"]}, source)
    publish(
        api,
        "result",
        {"submission_id": entry["id"], "placement_type": "overall", "rank": 3},
        source,
    )

    result = api.get(f"/editions/{held['id']}/results")["items"][0]
    assert result["project"] is None and result["team_id"] == team["id"]
    history = api.get(f"/intelligence/competition-history/{held['hackathon_id']}")
    winner = history["items"][0]["winners"][0]
    assert winner["project"] is None and winner["rank"] == 3


def test_a_submission_must_name_an_entrant(api):
    source = api.source("https://organiser.example/results")
    held = edition(api, source)
    body = {"edition_id": held["id"], "source_ids": [source]}
    api.post("/submissions", body, expect=422)
