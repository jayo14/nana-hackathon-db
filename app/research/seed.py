"""Publish hand-researched results from data/research, so no tokens are spent re-finding them.

  python -m app.research.seed

Running it again adds only what is new.
"""

import json
from collections import Counter
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.database import get_sessionmaker
from app.extraction.schemas import EventCandidate, Extraction, ResultCandidate
from app.models.enums import SourceAuthority
from app.research.promote import promote
from app.services import evidence, ingestion

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "data" / "research"


def _extraction(edition: dict) -> Extraction:
    name = " ".join(filter(None, (edition["series"], edition.get("number"))))
    event = EventCandidate(
        name=name,
        year=edition["year"],
        city=edition.get("city"),
        state=edition.get("state"),
        event_format="physical",
        held_in_nigeria=True,
        evidence_excerpt="",  # a research note, not a quotation
    )
    results = [
        ResultCandidate(
            event_name=name,
            project_or_team=item["name"],
            placement_type=item["type"],
            rank=item.get("rank"),
            category=item.get("category"),
            prize_amount=item.get("amount"),
            prize_currency=item.get("currency"),
            evidence_excerpt="",
        )
        for item in edition["results"]
    ]
    return Extraction(events=[event], results=results)


def seed(db: Session, directory: Path = DEFAULT_DIR) -> dict:
    queued: Counter = Counter()
    for path in sorted(directory.glob("*.json")):
        for edition in json.loads(path.read_text())["editions"]:
            source = evidence.add_source(
                db, edition["source"], authority=SourceAuthority(edition["authority"])
            )
            queued.update(ingestion.store_candidates(db, source, _extraction(edition)))
    return {"candidates": dict(queued), **promote(db)}


if __name__ == "__main__":
    with get_sessionmaker().begin() as session:
        print(json.dumps(seed(session), indent=1))
