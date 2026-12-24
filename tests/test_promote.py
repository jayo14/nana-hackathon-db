from app.extraction.schemas import EventCandidate, Extraction, ProjectCandidate, ResultCandidate
from app.models import Source
from app.models.enums import SourceAuthority
from app.research.promote import promote
from app.services import evidence, ingestion


def sighting(db, url, posted=None, **items) -> Source:
    source = evidence.add_source(
        db, url, authority=SourceAuthority.INDEPENDENT, published_at=posted
    )
    ingestion.store_candidates(db, source, Extraction(**items))
    return source


def event(name, year=None, city="Lagos"):
    return EventCandidate(name=name, year=year, city=city, evidence_excerpt=name)


def win(event_name, who, rank=1, why=None):
    return ResultCandidate(
        event_name=event_name,
        project_or_team=who,
        placement_type="overall",
        rank=rank,
        win_reason=why,
        prize_amount=1000,
        prize_currency="NGN",
        evidence_excerpt=f"{who} won",
    )


def find(api, query):
    return api.post("/intelligence/search", {"query": query}, "reader")["items"]


def test_an_extracted_winner_is_readable_without_approval(api, db):
    sighting(
        db,
        "https://news.example.com/a",
        events=[event("Wema Hackaholics 6.0", 2025)],
        projects=[
            ProjectCandidate(
                name="FarmLink",
                team_name="Team Sprout",
                event_name="Hackaholics 6.0",
                solution="Links farmers to processors",
                evidence_excerpt="FarmLink",
            )
        ],
        results=[win("Hackaholics 6.0", "Team Sprout", why="It already had paying farmers")],
    )
    promote(db)
    db.commit()
    (item,) = find(api, "farmers")
    (entry,) = item["entries"]
    assert entry["hackathon"]["name"] == "Hackaholics"
    assert entry["state"] == "Lagos"
    assert entry["results"][0]["win_reason"] == "It already had paying farmers"
    assert item["verification_status"] == "unverified"


def test_editions_of_one_series_stay_together_and_runs_do_not_repeat(api, db):
    for number, year in (("6.0", 2025), ("7.0", 2026)):
        sighting(
            db,
            f"https://news.example.com/{year}",
            events=[event(f"Hackaholics {number}", year)],
            results=[win(f"Wema Bank Hackaholics {number}", f"Winner{year}")],
        )
    first = promote(db)["published"]
    assert (first["hackathon"], first["edition"], first["result"]) == (1, 2, 2)
    assert promote(db)["published"] == {}


def test_nothing_is_filled_in_until_a_source_says_it(db):
    sighting(db, "https://news.example.com/x", results=[win("Mystery Hackathon", "Ada")])
    assert promote(db)["waiting"] == {"year_unknown": 1}
    sighting(
        db,
        "https://news.example.com/y",
        events=[event("Mystery Hackathon", 2026, city=None)],
    )
    assert promote(db)["waiting"] == {"place_unknown": 2}
    sighting(
        db,
        "https://news.example.com/z",
        events=[event("The Mystery Hackathon", 2026)],
    )
    assert "result" not in promote(db)["published"]  # a different name is a different event


def test_hackathons_are_listed_by_edition_with_winners_first(api, db):
    sighting(
        db,
        "https://news.example.com/list",
        events=[event("Cavista Hackathon", 2026)],
        results=[
            win("Cavista Hackathon", "Second Team", rank=2),
            win("Cavista Hackathon", "First Team"),
        ],
    )
    promote(db)
    db.commit()
    (item,) = api.get("/intelligence/hackathons", state="lagos", name="cavista")["items"]
    assert [e["team"] for e in item["entries"]] == [None, None]
    assert [e["project"]["name"] for e in item["entries"]] == ["First Team", "Second Team"]
    assert item["entries"][0]["results"][0]["prizes"][0]["currency"] == "NGN"
    assert item["entries"][0]["sources"]
    assert api.get("/intelligence/hackathons", state="FCT")["meta"]["total"] == 0
