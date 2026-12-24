"""Turn extracted candidates into published records, with no approval step.

  python -m app.research.promote

Everything published this way stays `unverified` and keeps its source, so a reader can tell it
from checked facts. A fact the page did not state is never filled in: an entry whose year or
place no source gives stays pending and is retried as more sources arrive. People are not
published.
"""

import json
from collections import Counter
from datetime import date

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_sessionmaker
from app.core.errors import DomainError
from app.discovery.series import split_name
from app.models import (
    Candidate,
    Edition,
    Hackathon,
    Project,
    Result,
    Source,
    Submission,
    Team,
)
from app.models.enums import CandidateState, PlacementType, ReviewState
from app.schemas.records import CREATE_SCHEMAS, NIGERIAN_STATES
from app.services import audit, evidence, records

ACTOR = "auto"
_DEAD = (ReviewState.MERGED, ReviewState.REJECTED, ReviewState.UNRESOLVED)
_CITIES = {
    "lagos": "Lagos",
    "yaba": "Lagos",
    "ikeja": "Lagos",
    "lekki": "Lagos",
    "victoria island": "Lagos",
    "abuja": "FCT",
    "fct": "FCT",
    "port harcourt": "Rivers",
    "enugu": "Enugu",
    "nsukka": "Enugu",
    "abeokuta": "Ogun",
    "ota": "Ogun",
    "ibadan": "Oyo",
}


class _Skip(Exception):
    """Why a candidate has to wait."""


def state_of(state: str | None, city: str | None) -> str | None:
    for text in (state, city):
        if not text:
            continue
        clean = text.strip().removesuffix(" State").casefold()
        for name in NIGERIAN_STATES:
            if name.casefold() == clean:
                return name
        if clean in _CITIES:
            return _CITIES[clean]
    return None


def _publish(db: Session, record_type: str, record) -> None:
    if record.review_state in _DEAD:
        raise _Skip("rejected_earlier")
    if record.review_state == ReviewState.CANDIDATE:
        for name, parent in records.parents(db, record):
            _publish(db, name, parent)
        record.review_state = ReviewState.APPROVED
        audit.record(db, ACTOR, "record.auto_publish", record_type, record.id)


def _make(db: Session, record_type: str, sources: list, excerpt: str | None, **fields):
    data = CREATE_SCHEMAS[record_type](source_ids=sources, excerpt=excerpt, **fields)
    record = records.create(db, record_type, data, ACTOR)
    _publish(db, record_type, record)
    return record


def _named(db: Session, model, name: str, *where):
    stmt = select(model).where(func.lower(model.name) == name.lower(), *where)
    return db.scalars(stmt.where(model.review_state != ReviewState.MERGED).limit(1)).first()


class _Run:
    def __init__(self, db: Session):
        self.db, self.made = db, Counter()
        self.pending = list(
            db.scalars(
                select(Candidate)
                .where(Candidate.kind != "judge", Candidate.state != CandidateState.REJECTED)
                .order_by(Candidate.created_at)
            )
        )
        # What any source says about an edition, so a winners post can borrow the venue.
        self.facts: dict[tuple, dict] = {}
        self.years: dict[str, set[int]] = {}
        known, self.pending = (
            self.pending,
            [c for c in self.pending if c.state == CandidateState.PENDING],
        )
        for candidate in known:
            if candidate.kind == "event":
                payload = candidate.payload
                series, number, year = self.read(candidate, payload["name"])
                if year:
                    self.years.setdefault(series.casefold(), set()).add(year)
                for key in filter(None, ((series.casefold(), number), (series.casefold(), year))):
                    facts = self.facts.setdefault(key, {})
                    for field, value in payload.items():
                        if value and not facts.get(field):
                            facts[field] = value

    def read(self, candidate: Candidate, event_name: str) -> tuple[str, str | None, int | None]:
        series, number, year = split_name(event_name)
        payload = candidate.payload
        start = payload.get("start_date") or payload.get("end_date")
        published = self.db.get(Source, candidate.source_id).published_at
        year = payload.get("year") or year or (date.fromisoformat(start).year if start else None)
        return series, number, year or (published.year if published else None)

    def sources(self, candidate: Candidate) -> list:
        return [candidate.source_id, *candidate.payload.get("also_seen_in", [])]

    def edition(self, candidate: Candidate, event_name: str) -> Edition:
        db = self.db
        series, number, year = self.read(candidate, event_name)
        if not year and number:  # another source may have dated this numbered edition
            year = self.facts.get((series.casefold(), number), {}).get("year")
        if not year and len(self.years.get(series.casefold(), ())) == 1:
            (year,) = self.years[series.casefold()]
        hackathon = _named(db, Hackathon, series)
        edition = None
        if hackathon:
            mine = select(Edition).where(
                Edition.hackathon_id == hackathon.id, Edition.review_state != ReviewState.MERGED
            )
            if number:
                edition = db.scalars(mine.where(Edition.label == number)).first()
            if edition is None and year:
                edition = db.scalars(mine.where(Edition.year == year)).first()
        if edition:
            _publish(db, "edition", edition)
            return edition
        if not year:
            raise _Skip("year_unknown")
        key = (series.casefold(), number)
        facts = self.facts.get(key if number else (series.casefold(), year), {})
        excerpt = candidate.payload["evidence_excerpt"] or None
        state = state_of(facts.get("state"), facts.get("city"))
        online = facts.get("event_format") == "virtual"
        in_nigeria = bool(state or facts.get("held_in_nigeria"))
        if not (in_nigeria or online):
            raise _Skip("place_unknown")
        sources = self.sources(candidate)
        if hackathon is None:
            hackathon = _make(db, "hackathon", sources, excerpt, name=series)
            self.made["hackathon"] += 1
        location = None
        if state:
            location = _make(db, "location", sources, excerpt, state=state, city=facts.get("city"))
        edition = _make(
            db,
            "edition",
            sources,
            excerpt,
            hackathon_id=hackathon.id,
            label=number or str(year),
            year=year,
            start_date=facts.get("start_date"),
            end_date=facts.get("end_date"),
            location_id=location and location.id,
            event_format=facts.get("event_format") or "unknown",
            nigeria_link="held_in_nigeria" if in_nigeria else "nigerian_hosted_online",
        )
        self.made["edition"] += 1
        return edition

    def entry(self, candidate, edition, project_name=None, team_name=None) -> Submission:
        """The entry in this edition going by either name, created if there is none."""
        db, excerpt = self.db, candidate.payload["evidence_excerpt"] or None
        rows = db.execute(
            select(Submission, Project, Team)
            .outerjoin(Project, Project.id == Submission.project_id)
            .outerjoin(Team, Team.id == Submission.team_id)
            .where(Submission.edition_id == edition.id)
        ).all()
        wanted = {n.casefold() for n in (project_name, team_name) if n}
        for submission, project, team in rows:
            if wanted & {x.name.casefold() for x in (project, team) if x}:
                _publish(db, "submission", submission)
                return submission
        sources = self.sources(candidate)
        payload = candidate.payload
        project = team = None
        if project_name:
            project = _make(
                db,
                "project",
                sources,
                excerpt,
                name=project_name,
                problem=payload.get("problem"),
                solution=payload.get("solution"),
                technologies=payload.get("technologies") or [],
            )
            self.made["project"] += 1
            if url := payload.get("repository_url"):
                if url.startswith(("http://", "https://")):
                    _make(
                        db,
                        "project_artifact",
                        sources,
                        excerpt,
                        project_id=project.id,
                        kind="repository",
                        url=url,
                    )
        if team_name:
            team = _make(db, "team", sources, excerpt, name=team_name)
        submission = _make(
            db,
            "submission",
            sources,
            excerpt,
            edition_id=edition.id,
            project_id=project and project.id,
            team_id=team and team.id,
        )
        self.made["submission"] += 1
        return submission

    def event(self, candidate) -> None:
        self.edition(candidate, candidate.payload["name"])

    def project(self, candidate) -> None:
        payload = candidate.payload
        if not payload.get("event_name"):
            raise _Skip("event_unknown")
        edition = self.edition(candidate, payload["event_name"])
        self.entry(candidate, edition, payload["name"], payload.get("team_name"))

    def result(self, candidate) -> None:
        db, payload = self.db, candidate.payload
        edition = self.edition(candidate, payload["event_name"])
        # A result names "the project or the team"; an existing entry under either one wins.
        submission = self.entry(candidate, edition, project_name=payload["project_or_team"])
        kind = PlacementType(payload["placement_type"])
        ranked = kind in (PlacementType.OVERALL, PlacementType.CATEGORY, PlacementType.TRACK)
        rank = payload.get("rank") if ranked else None
        category = payload.get("category")
        if kind == PlacementType.CATEGORY and not category:
            category = "not stated"
        same = db.scalars(
            select(Result).where(
                Result.submission_id == submission.id,
                Result.placement_type == kind,
                Result.rank.is_not_distinct_from(rank),
                Result.category.is_not_distinct_from(category),
            )
        ).first()
        sources = self.sources(candidate)
        excerpt = payload["evidence_excerpt"] or None
        if same:
            predicate, value = records._primary_value("result", same)
            evidence.add_claim(
                db,
                subject_type="result",
                subject_id=same.id,
                predicate=predicate,
                value=value,
                source_ids=sources,
                actor=ACTOR,
            )
            same.win_reason = same.win_reason or payload.get("win_reason")
            return
        result = _make(
            db,
            "result",
            sources,
            excerpt,
            submission_id=submission.id,
            placement_type=kind,
            rank=rank,
            category=category,
            win_reason=payload.get("win_reason"),
        )
        self.made["result"] += 1
        amount, currency = payload.get("prize_amount"), payload.get("prize_currency")
        if amount or payload.get("prize_description"):
            known = bool(amount and currency and len(currency) == 3)
            _make(
                db,
                "prize",
                sources,
                excerpt,
                result_id=result.id,
                kind="cash" if known else "other",
                amount=round(amount, 2) if known else None,
                currency=currency.upper() if known else None,
                description=payload.get("prize_description"),
                state="announced",
            )


def promote(db: Session) -> dict:
    """Publish every pending candidate that says enough. One run at a time."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext("nhi.promote"))))
    run = _Run(db)
    waiting: Counter = Counter()
    order = {"event": 0, "project": 1, "result": 2}
    for candidate in sorted(run.pending, key=lambda c: order[c.kind]):
        made = run.made.copy()
        try:
            with db.begin_nested():
                getattr(run, candidate.kind)(candidate)
                candidate.state = CandidateState.PROMOTED
                candidate.decided_by = ACTOR
        except _Skip as why:
            run.made = made
            waiting[str(why)] += 1
        except (DomainError, ValidationError):
            run.made = made
            waiting["invalid"] += 1
    return {"published": dict(run.made), "waiting": dict(waiting)}


if __name__ == "__main__":
    with get_sessionmaker().begin() as session:
        print(json.dumps(promote(session), indent=1))
