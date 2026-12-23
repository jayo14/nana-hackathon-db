"""Build reviewed records through the public API."""

PATHS = {
    "hackathon": "hackathons",
    "edition": "editions",
    "location": "locations",
    "person": "people",
    "team": "teams",
    "team_membership": "team-memberships",
    "project": "projects",
    "submission": "submissions",
    "result": "results",
}


def publish(api, record_type: str, body: dict, source: str, status: str = "verified") -> dict:
    """Create, assess the evidence, then approve."""
    record = api.post(f"/{PATHS[record_type]}", {**body, "source_ids": [source]})
    claims = api.get("/claims", "reviewer", subject_type=record_type, subject_id=record["id"])
    api.post(f"/claims/{claims['items'][0]['id']}/status", {"status": status})
    return api.post(
        f"/reviews/records/{record_type}/{record['id']}",
        {"decision": "approve", "reason": "checked against source"},
    )


def edition(api, source: str, name: str = "Test Hackathon", year: int = 2025, state="Lagos"):
    location = publish(api, "location", {"state": state}, source)
    hackathon = publish(api, "hackathon", {"name": name}, source)
    return publish(
        api,
        "edition",
        {
            "hackathon_id": hackathon["id"],
            "label": str(year),
            "year": year,
            "location_id": location["id"],
            "nigeria_link": "held_in_nigeria",
        },
        source,
    )
