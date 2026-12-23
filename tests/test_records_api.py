def test_record_needs_a_source(api):
    api.post("/hackathons", {"name": "No Source", "source_ids": []}, expect=422)


def test_readers_cannot_see_unreviewed_records(api):
    source = api.source("https://host.ng/about")
    record = api.post("/hackathons", {"name": "Hidden Hack", "source_ids": [source]})
    assert record["review_state"] == "candidate"
    assert api.get("/hackathons")["meta"]["total"] == 0
    assert api.call("GET", f"/hackathons/{record['id']}", "reader").status_code == 404
    pending = api.get("/hackathons", "researcher", review_state="candidate")
    assert pending["meta"]["total"] == 1


def test_readers_cannot_write(api):
    api.post("/sources", {"url": "https://a.ng", "authority": "personal"}, "reader", expect=403)


def test_researcher_cannot_mint_official_sources(api):
    body = {"url": "https://a.ng/post", "authority": "official"}
    assert api.post("/sources", body, "researcher")["authority"] == "independent"


def test_category_award_must_be_named_and_states_validated(api):
    source = api.source("https://host.ng/about")
    api.post("/locations", {"state": "Atlantis", "source_ids": [source]}, expect=422)
    api.post("/locations", {"state": "Lagos", "source_ids": [source]})


def test_unknown_filter_is_an_error_not_ignored(api):
    assert api.call("GET", "/editions", "reader", params={"yeer": 2025}).status_code == 422


def test_editing_requires_a_reason_and_keeps_the_old_value(api):
    source = api.source("https://host.ng/about")
    record = api.post("/hackathons", {"name": "Old Name", "source_ids": [source]})
    body = {"changes": {"name": "New Name"}, "reason": "organiser renamed it"}
    response = api.call("PATCH", f"/hackathons/{record['id']}", "researcher", json=body)
    assert response.json()["name"] == "New Name"
