"""Read the hand-researched event files under data/pilot and data/collection."""

import json
from pathlib import Path

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "data" / "pilot"
COLLECTION_DIR = DEFAULT_DIR.parent / "collection"


def load_events(directory: Path = DEFAULT_DIR) -> list[dict]:
    """Every event, with names and withheld links merged in when people.json is present."""
    events = [json.loads(p.read_text()) for p in sorted((directory / "events").glob("*.json"))]
    private = directory / "people.json"
    people = json.loads(private.read_text()) if private.exists() else {}
    for event in events:
        extra = people.get(event["id"], {})
        for key, url in extra.get("withheld_sources", {}).items():
            event["sources"][key]["url"] = url
        event["judges"] = extra.get("judges", [])
        event["members"] = extra.get("members", [])
        for key, source in extra.get("sources", {}).items():
            event["sources"].setdefault(key, source)
    return events
