from tests.helpers import edition, publish


def person(api, name, source):
    return api.post("/people", {"name": name, "source_ids": [source]})


def test_cannot_approve_without_assessed_evidence(api):
    source = api.source("https://host.ng/a")
    record = person(api, "Ada Example", source)
    api.post(
        f"/reviews/records/person/{record['id']}",
        {"decision": "approve", "reason": "looks fine"},
        expect=422,
    )


def test_cannot_approve_before_parents(api):
    source = api.source("https://host.ng/a")
    hack = api.post("/hackathons", {"name": "Parent", "source_ids": [source]})
    body = {
        "hackathon_id": hack["id"],
        "label": "1",
        "year": 2025,
        "nigeria_link": "held_in_nigeria",
        "source_ids": [source],
    }
    child = api.post("/editions", body)
    claim = api.get("/claims", "reviewer", subject_type="edition", subject_id=child["id"])
    api.post(f"/claims/{claim['items'][0]['id']}/status", {"status": "verified"})
    api.post(
        f"/reviews/records/edition/{child['id']}",
        {"decision": "approve", "reason": "checked"},
        expect=422,
    )


def test_similar_names_open_a_task_and_never_merge(api):
    source = api.source("https://host.ng/a")
    first = person(api, "Samuel John", source)
    second = person(api, "John Samuel", source)
    tasks = api.get("/reviews/tasks", "researcher", kind="duplicate")["items"]
    assert tasks[0]["details"]["other_ids"] == [first["id"]]
    assert api.get(f"/people/{second['id']}", "researcher")["review_state"] == "candidate"


def test_shared_identifier_opens_review(api):
    source = api.source("https://host.ng/a")
    first, second = person(api, "Aa Bb", source), person(api, "Zz Yy", source)
    body = {"entity_type": "person", "platform": "github", "source_id": source}
    api.post("/identifiers", {**body, "entity_id": first["id"], "value": "@Handle"})
    url = "https://github.com/handle"
    reply = api.post("/identifiers", {**body, "entity_id": second["id"], "value": url}, expect=409)
    assert reply["review_task_id"]
    assert len(api.get("/reviews/tasks", "researcher", kind="duplicate")["items"]) == 1


def test_merge_moves_history_and_can_be_undone(api):
    source = api.source("https://host.ng/a")
    keep = publish(api, "person", {"name": "Keep Person"}, source)
    dupe = publish(api, "person", {"name": "Dupe Entry"}, source)
    team = publish(api, "team", {"name": "Team One"}, source)
    publish(api, "team_membership", {"team_id": team["id"], "person_id": dupe["id"]}, source)

    body = {"record_type": "person", "source_id": dupe["id"], "target_id": keep["id"]}
    history = api.post("/merges", {**body, "reason": "same GitHub account"})
    members = api.get(f"/teams/{team['id']}")["members"]
    assert [m["person_id"] for m in members] == [keep["id"]]
    redirected = api.get(f"/people/{dupe['id']}")
    assert redirected["id"] == keep["id"]

    api.post(f"/merges/{history['id']}/revert", {})
    members = api.get(f"/teams/{team['id']}")["members"]
    assert [m["person_id"] for m in members] == [dupe["id"]]


def test_cannot_reject_a_record_others_depend_on(api):
    source = api.source("https://host.ng/a")
    record = edition(api, source)
    api.post(
        f"/reviews/records/hackathon/{record['hackathon_id']}",
        {"decision": "reject", "reason": "mistake"},
        expect=409,
    )
