"""Load the reference set as candidate records. Nothing is approved.

Usage: python -m app.pilot.loader [directory]
"""

import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_sessionmaker
from app.models import Hackathon
from app.models.enums import SourceAuthority
from app.pilot.dataset import DEFAULT_DIR, load_events
from app.schemas.records import CREATE_SCHEMAS
from app.services import evidence, records

ACTOR = "pilot-loader"


class _Event:
    def __init__(self, db: Session, event: dict, counts: Counter):
        self.db, self.event, self.counts = db, event, counts
        self.sources = {
            key: evidence.add_source(
                db,
                s["url"],
                authority=SourceAuthority(s["authority"]),
                title=s.get("title"),
            ).id
            for key, s in event["sources"].items()
            if "url" in s
        }
        self.cache: dict[tuple, object] = {}

    def cited(self, item: dict) -> list:
        keys = [item["src"]] if isinstance(item["src"], str) else item["src"]
        return [self.sources[k] for k in keys if k in self.sources]

    def add(self, record_type: str, item: dict, **fields):
        """Create a record from a cited item, or None if its sources are withheld."""
        ids = self.cited(item)
        if not ids:
            self.counts["skipped_no_public_source"] += 1
            return None
        data = CREATE_SCHEMAS[record_type](source_ids=ids[:1], excerpt=item["quote"], **fields)
        record = records.create(self.db, record_type, data, ACTOR)
        if ids[1:]:  # the quote belongs to the first source only
            predicate, value = records._primary_value(record_type, record)
            evidence.add_claim(
                self.db,
                subject_type=record_type,
                subject_id=record.id,
                predicate=predicate,
                value=value,
                source_ids=ids[1:],
                actor=ACTOR,
            )
        self.counts[record_type] += 1
        return record

    def once(self, record_type: str, key: str, item: dict, **fields):
        """Reuse a record the reference files name identically within one event."""
        if (record_type, key) not in self.cache:
            record = self.add(record_type, item, **fields)
            if record is None:
                return None
            self.cache[record_type, key] = record
        return self.cache[record_type, key]


def _load_entry(loader: _Event, edition, entry: dict) -> None:
    team = project = None
    if name := entry.get("team"):
        team = loader.once("team", name, entry, name=name)
    if name := entry.get("project"):
        project = loader.once(
            "project",
            name,
            entry,
            name=name,
            summary=entry.get("summary"),
            domains=entry.get("domains", []),
        )
    if not (team or project):
        return
    submission = loader.add(
        "submission",
        entry,
        edition_id=edition.id,
        team_id=team and team.id,
        project_id=project and project.id,
    )
    if submission is None:
        return
    linked = set()  # one page can serve as both the code and the demo
    for kind in ("repository", "demo"):
        if project and (url := entry.get(kind)) and url not in linked:
            linked.add(url)
            loader.add("project_artifact", entry, project_id=project.id, kind=kind, url=url)
    for item in entry["results"]:
        result = loader.add(
            "result",
            item,
            submission_id=submission.id,
            placement_type=item["type"],
            rank=item.get("rank"),
            category=item.get("category"),
        )
        if result and (prize := item.get("prize")):
            loader.add(
                "prize",
                prize,
                result_id=result.id,
                kind=prize["kind"],
                amount=prize["amount"],
                currency=prize["currency"],
                state=prize["state"],
            )


def _load_people(loader: _Event, editions: dict) -> None:
    for judge in loader.event["judges"]:
        person = loader.once("person", judge["name"], judge, name=judge["name"])
        if person:
            if edition := editions.get(judge["edition"]):
                loader.add("judging_assignment", judge, edition_id=edition.id, person_id=person.id)
    for member in loader.event["members"]:
        team = loader.cache.get(("team", member["team"]))
        person = team and loader.once("person", member["name"], member, name=member["name"])
        if person:
            loader.add("team_membership", member, team_id=team.id, person_id=person.id)


def _load_event(db: Session, event: dict, organisations: dict, counts: Counter) -> None:
    loader = _Event(db, event, counts)
    if not any(loader.cited(e) for e in event["editions"]):  # every source is withheld
        counts["skipped_no_public_source"] += 1
        return
    loader.cache.update(organisations)
    organisers = []
    for item in event["organisers"]:
        organisation = loader.once("organization", item["name"], item, name=item["name"])
        if organisation:
            organisations["organization", item["name"]] = organisation
            organisers.append((organisation, item))
    host = next((o for o, i in organisers if i["role"] == "host"), None)
    info = event["hackathon"]
    hackathon = loader.add(
        "hackathon",
        next(e for e in event["editions"] if loader.cited(e)),
        name=info["name"],
        aliases=info.get("aliases", []),
        organizer_id=host and host.id,
        recurrence=info.get("recurrence"),
        first_known_year=info.get("first_known_year"),
    )
    editions = {}
    for item in event["editions"]:
        if not loader.cited(item):
            counts["skipped_no_public_source"] += 1
            continue
        location = None
        if item.get("state"):  # online editions have nowhere to be
            location = loader.add(
                "location",
                item,
                state=item["state"],
                city=item.get("city"),
                venue=item.get("venue"),
            )
        edition = editions[item["label"]] = loader.add(
            "edition",
            item,
            hackathon_id=hackathon.id,
            label=item["label"],
            year=item["year"],
            start_date=item.get("start_date"),
            end_date=item.get("end_date"),
            location_id=location and location.id,
            event_format=item.get("format", "unknown"),
            nigeria_link=item.get("nigeria_link", "held_in_nigeria"),
            theme=item.get("theme"),
            participant_count=item.get("participant_count"),
            reported_submission_count=item.get("submission_count"),
        )
        for organisation, organiser in organisers:
            loader.add(
                "edition_organization",
                organiser,
                edition_id=edition.id,
                organization_id=organisation.id,
                role=organiser["role"],
            )
        for entry in item["entries"]:
            _load_entry(loader, edition, entry)
    _load_people(loader, editions)
    for dispute in event["conflicts"]:
        for claim in dispute["claims"]:
            if (ids := loader.cited(claim)) and dispute["edition"] in editions:
                evidence.add_claim(
                    db,
                    subject_type="edition",
                    subject_id=editions[dispute["edition"]].id,
                    predicate=dispute["field"],
                    value={"value": claim["value"]},
                    source_ids=ids,
                    actor=ACTOR,
                    excerpt=claim["quote"],
                )


def load(db: Session, directory: Path = DEFAULT_DIR) -> dict:
    """Add events that aren't loaded yet. Returns how many records of each type were made."""
    counts: Counter = Counter()
    organisations: dict = {}
    loaded = set(db.scalars(select(Hackathon.name)))
    for event in load_events(directory):
        if event["hackathon"]["name"] in loaded:
            counts["events_already_loaded"] += 1
            continue
        _load_event(db, event, organisations, counts)
    db.flush()
    return dict(counts)


if __name__ == "__main__":
    with get_sessionmaker().begin() as session:
        print(load(session, Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR))
