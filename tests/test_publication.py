"""Ways unreviewed or unsupported data could reach a reader."""

from tests.helpers import edition, publish


def claim_of(api, record_type, record_id):
    reply = api.get("/claims", "reviewer", subject_type=record_type, subject_id=record_id)
    return reply["items"][0]


def test_sources_of_unreviewed_records_are_hidden_from_readers(api):
    source = api.source("https://host.ng/draft")
    api.post("/projects", {"name": "Draft", "source_ids": [source]})
    assert api.call("GET", f"/sources/{source}", "reader").status_code == 404


def test_losing_all_support_withdraws_dependent_records_too(api):
    source = api.source("https://host.ng/a")
    record = edition(api, source)
    claim = claim_of(api, "hackathon", record["hackathon_id"])
    api.post(f"/claims/{claim['id']}/retract", {"reason": "event never happened"})
    assert api.call("GET", f"/editions/{record['id']}", "reader").status_code == 404


def test_contradicting_evidence_marks_the_claim_conflicting(api):
    source = api.source("https://host.ng/a")
    project = publish(api, "project", {"name": "Disputed"}, source)
    api.post(
        "/claims",
        {
            "subject_type": "project",
            "subject_id": project["id"],
            "predicate": "exists",
            "value": {"exists": True},
            "stance": "contradicts",
            "source_ids": [api.source("https://news.ng/denial", "independent")],
        },
        "researcher",
    )
    assert api.get(f"/projects/{project['id']}")["verification_status"] == "conflicting"
    assert api.get("/reviews/tasks", "researcher", kind="conflict")["items"]


def test_platform_posts_are_never_independent(api):
    body = {"url": "https://linkedin.com/posts/z", "authority": "independent"}
    assert api.post("/sources", body)["authority"] == "personal"


def test_identifiers_on_published_people_need_a_reviewer(api):
    source = api.source("https://host.ng/a")
    person = publish(api, "person", {"name": "Public Person"}, source)
    body = {"entity_type": "person", "entity_id": person["id"], "source_id": source}
    api.post("/identifiers", {**body, "platform": "x", "value": "someone"}, "researcher", 403)
