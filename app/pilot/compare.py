"""Score pipeline candidates against the reference set.

The reference is not a census, so an unmatched prediction is "not in the reference", not
"wrong". Precision here is a floor until someone adjudicates the unmatched list.
"""

import re

_NOISE = re.compile(r"\b(the|team|hackathon|20\d\d)\b")


def norm(name: str | None) -> str:
    text = _NOISE.sub(" ", (name or "").casefold())
    return re.sub(r"[\W_]+", "", text)


def match_event(name: str | None, events: list[dict]) -> str | None:
    wanted = norm(name)
    if not wanted:
        return None
    for event in events:
        info = event["hackathon"]
        for alias in [info["name"], *info.get("aliases", [])]:
            known = norm(alias)
            if known and (known in wanted or wanted in known):
                return event["id"]
    return None


def reference(events: list[dict]) -> dict:
    """Each category maps a reference item to the set of keys that count as finding it."""
    items: dict = {"events": {}, "entrants": {}, "people": {}, "results": {}}
    for event in events:
        eid = event["id"]
        for edition in event["editions"]:
            items["events"][eid, edition["year"]] = {(eid, edition["year"])}
            for entry in edition["entries"]:
                names = {norm(entry[k]) for k in ("team", "project") if k in entry}
                key = (eid, edition["label"], *sorted(names))
                items["entrants"][key] = {(eid, n) for n in names}
                for result in entry["results"]:
                    if result["type"] == "participant":
                        continue
                    items["results"][*key, result["type"], result.get("rank")] = {
                        (eid, n, result["type"], result.get("rank")) for n in names
                    }
        for person in [*event.get("judges", []), *event.get("members", [])]:
            items["people"][eid, norm(person["name"])] = {(eid, norm(person["name"]))}
    return items


def predicted(candidates: list[tuple[str, dict]], events: list[dict]) -> dict:
    """Candidates as (kind, payload). An unrecognised event leaves the event id as None."""
    items: dict = {"events": set(), "entrants": set(), "people": set(), "results": set()}
    for kind, payload in candidates:
        eid = match_event(payload.get("name" if kind == "event" else "event_name"), events)
        if kind == "event":
            items["events"].add((eid or norm(payload["name"]), payload.get("year")))
        elif kind == "judge":
            items["people"].add((eid, norm(payload["name"])))
        elif kind == "project":
            items["entrants"].add((eid, norm(payload["name"])))
            items["people"].update((eid, norm(n)) for n in payload.get("member_names", []))
        elif kind == "result":
            name = norm(payload["project_or_team"])
            items["entrants"].add((eid, name))
            items["results"].add((eid, name, payload["placement_type"], payload.get("rank")))
    return items


def score(expected: dict, found: set) -> dict:
    accepted = set().union(*expected.values()) if expected else set()
    hit = [key for key, forms in expected.items() if forms & found]
    unmatched = sorted(found - accepted, key=str)
    return {
        "reference": len(expected),
        "found": len(hit),
        "predicted": len(found),
        "recall": round(len(hit) / len(expected), 3) if expected else None,
        "precision_floor": (
            round((len(found) - len(unmatched)) / len(found), 3) if found else None
        ),
        "missed": sorted((k for k in expected if k not in hit), key=str),
        "not_in_reference": unmatched,
    }


def compare(events: list[dict], candidates: list[tuple[str, dict]]) -> dict:
    expected, found = reference(events), predicted(candidates, events)
    return {category: score(expected[category], found[category]) for category in expected}
