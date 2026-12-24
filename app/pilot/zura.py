"""Load Zura Hack's official results page as candidate records.

  python -m app.pilot.zura            retrieves the page (needs NHI_FIRECRAWL_API_KEY)
  python -m app.pilot.zura FILE.md    reads a saved markdown copy instead

Participants' names and links go to the database only, never into this repository.
Publish afterwards with app.pilot.publish.
"""

import json
import re
import sys
import tempfile
import uuid
from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_sessionmaker
from app.discovery.firecrawl import FirecrawlAdapter
from app.models import Edition, Hackathon, ReviewTask, Submission
from app.models.enums import ReviewTaskKind, TaskStatus
from app.pilot.loader import ACTOR, load
from app.services import review

NAME = "Zura Hack"
URL = "https://www.zura.com.ng/hackathon/beta-edition"
TRACKS = ("AI and agents", "Fintech and payments", "Social impact")
LINKS = {"Demo": "demo", "Code": "repository"}
PRIZES = {1: 500, 2: 300, 3: 200}


def _entry(block: str) -> dict:
    lines = [re.sub(r"\\(.)", r"\1", line.strip()) for line in block.splitlines() if line.strip()]
    name_at = next(i for i, line in enumerate(lines) if line.startswith("### "))
    meta_at = next(i for i, line in enumerate(lines) if line.endswith(TRACKS) and " · " in line)
    rank = int(lines[0].split()[0].rstrip("."))
    pitch = " ".join(lines[name_at + 1 : meta_at])
    team, _, track = lines[meta_at].rsplit(" · ", 2)
    entry = {
        "src": "results",
        "quote": pitch or lines[meta_at],
        "project": lines[name_at].removeprefix("### "),
        "team": team,
        "summary": pitch or None,
        "domains": [track],
        "results": [{"type": "overall", "rank": rank, "src": ["results"], "quote": lines[meta_at]}],
    }
    for label, url in re.findall(r"\[(\w+)[^\]]*\]\((https?://[^)\s]+)\)", " ".join(lines)):
        if label in LINKS and "." in url.split("/")[2]:  # the page shows private repos as //private
            entry[LINKS[label]] = url
    if rank in PRIZES:
        entry["results"][0]["prize"] = {
            "src": "results",
            "quote": f"${PRIZES[rank]}",
            "kind": "cash",
            "amount": PRIZES[rank],
            "currency": "USD",
            "state": "announced",
        }
    return entry


def parse(markdown: str) -> dict:
    """The page as one reference event. Raises unless every listed project is read."""
    total = re.search(r"(\d+)\s*projects", markdown)
    blocks = re.split(r"^(?=\d{3}\. \d+\.)", markdown, flags=re.M)[1:]
    if not total or len(blocks) != int(total[1]):
        raise ValueError(f"Read {len(blocks)} entries; the page format may have changed")
    entries = [_entry(b) for b in blocks]
    # Two teams can share a label, and records are matched by name within an event.
    for field in ("team", "project"):
        counts = Counter(e[field] for e in entries)
        for e in entries:
            if counts[e[field]] > 1:
                e[field] = f"{e[field]} (rank {e['results'][0]['rank']})"
    edition = {
        "label": "Beta Edition",
        "year": 2026,
        "start_date": "2026-12-07",
        "end_date": "2026-12-20",
        "format": "virtual",
        "nigeria_link": "nigerian_hosted_online",
        "submission_count": len(entries),
        "src": "results",
        "quote": "Dates7 Dec – 20 Dec 2026",
        "entries": entries,
    }
    return {
        "id": "zura-hack-beta",
        "hackathon": {"name": NAME},
        "sources": {"results": {"url": URL, "authority": "official"}},
        "organisers": [],
        "editions": [edition],
        "conflicts": [],
    }


def keep_rows_apart(db: Session) -> int:
    """Close look-alike name flags between rows of the organiser's ranked list.

    The list counts each row as its own entry. Nothing is merged, and a look-alike from
    anywhere else stays open for a person to decide.
    """
    rows = db.execute(
        select(Submission.team_id, Submission.project_id)
        .join(Edition)
        .join(Hackathon)
        .where(Hackathon.name == NAME)
    ).all()
    listed = {i for row in rows for i in row if i}
    tasks = db.scalars(
        select(ReviewTask).where(
            ReviewTask.kind == ReviewTaskKind.DUPLICATE, ReviewTask.status == TaskStatus.OPEN
        )
    )
    closed = 0
    for task in list(tasks):
        pair = [task.subject_id, *map(uuid.UUID, task.details["other_ids"])]
        if listed.issuperset(pair):
            review.resolve_task(db, task.id, "Separate rows in the official ranking", ACTOR)
            closed += 1
    return closed


def main() -> None:
    if len(sys.argv) > 1:
        markdown = Path(sys.argv[1]).read_text()
    else:
        markdown = FirecrawlAdapter(get_settings().firecrawl_api_key).fetch(URL).text
    with tempfile.TemporaryDirectory() as directory:
        (Path(directory) / "events").mkdir()
        (Path(directory) / "events" / "zura.json").write_text(json.dumps(parse(markdown)))
        with get_sessionmaker().begin() as db:
            counts = load(db, Path(directory))
            print({**counts, "look_alike_names_kept_apart": keep_rows_apart(db)})


if __name__ == "__main__":
    main()
