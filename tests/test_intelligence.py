from tests.helpers import edition, publish


def seed(api):
    official = api.source("https://host.ng/results")
    post = api.source("https://linkedin.com/posts/me", "personal")
    person = publish(api, "person", {"name": "Winner Person"}, official)
    team = publish(api, "team", {"name": "Builders"}, official)
    publish(api, "team_membership", {"team_id": team["id"], "person_id": person["id"]}, official)
    for year, source, status, kind, category in [
        (2024, official, "verified", "overall", None),
        (2025, post, "self_reported", "overall", None),
        (2026, official, "verified", "category", "Health"),
    ]:
        ed = edition(api, official, f"Cup {year}", year)
        project = publish(
            api,
            "project",
            {"name": f"Clinic{year}", "problem": "maternal healthcare risk detection"},
            official,
        )
        entry = publish(
            api,
            "submission",
            {"edition_id": ed["id"], "project_id": project["id"], "team_id": team["id"]},
            official,
        )
        body = {"submission_id": entry["id"], "placement_type": kind, "rank": 1}
        publish(api, "result", {**body, "category": category}, source, status)
    return person, ed


def test_win_counts_never_mix_evidence_grades_or_award_types(api):
    person, _ = seed(api)
    reply = api.get("/intelligence/recurring-winners", minimum_wins=1)
    item = reply["items"][0]
    assert item["person_id"] == person["id"]
    assert (item["verified_wins"], item["self_reported_wins"]) == (1, 1)
    assert item["category_wins"] == {"verified": 1}
    assert api.get("/intelligence/recurring-winners", minimum_wins=2)["items"] == []


def test_search_cites_sources_and_applies_filters(api):
    seed(api)
    body = {
        "query": "Winning healthcare hackathon projects in Nigeria",
        "filters": {"year_from": 2024, "states": ["Lagos"], "result_types": ["first"]},
        "include": ["teams", "people", "sources"],
    }
    reply = api.post("/intelligence/search", body, "reader")
    # The category award is not an overall first place.
    assert sorted(i["project"]["name"] for i in reply["items"]) == ["Clinic2024", "Clinic2025"]
    assert all(i["sources"] for i in reply["items"])
    assert reply["items"][0]["entries"][0]["people"][0]["name"] == "Winner Person"


def test_search_tolerates_hostile_input_and_hides_candidates(api):
    source = api.source("https://host.ng/x")
    api.post("/projects", {"name": "Secret Draft", "source_ids": [source]})
    for query in ["secret draft", "a & | ! :* '", "hackathon"]:
        assert api.post("/intelligence/search", {"query": query}, "reader")["items"] == []


def test_history_and_coverage_show_unknowns(api):
    _, ed = seed(api)
    history = api.get(f"/intelligence/competition-history/{ed['hackathon_id']}")["items"]
    assert history[0]["judge_ids"] is None and history[0]["prize_totals"] is None
    reply = api.get(f"/editions/{ed['id']}/submissions")
    assert reply["coverage"]["reported"] is None and reply["coverage"]["found"] == 1
    assert api.get(f"/editions/{ed['id']}/judges")["known"] is False


def test_coverage_is_reported_per_field(api):
    seed(api)
    reply = api.get("/quality/coverage")
    row = next(r for r in reply["editions"] if r["year"] == 2024)
    assert (row["with_results"], row["with_judges"], row["state"]) == (1, 0, "Lagos")
    assert reply["placements_by_status"] == {"verified": 2, "self_reported": 1}
