"""Prioritised search queries. Deliberately not the full cross-product of the vocabulary."""

from itertools import zip_longest

from app.schemas.records import NIGERIAN_STATES

# Search phrasing per priority state.
PRIORITY_PLACES = {
    "Lagos": ["Lagos"],
    "FCT": ["Abuja", "FCT"],
    "Enugu": ["Enugu"],
    "Rivers": ["Port Harcourt", "Rivers State"],
    "Ogun": ["Ogun State"],
}
EVENT_TERMS = ["hackathon", "innovation challenge", "coding competition", "AI challenge"]
OUTCOME_TERMS = ["winners", "finalists", "projects", "judges", "prizes"]
YEARS = [2026, 2025, 2024]


def _priority_queries(years: list[int]) -> list[str]:
    places = [p for names in PRIORITY_PLACES.values() for p in names]
    return [
        f'"{place}" "{EVENT_TERMS[0]}" {year} {OUTCOME_TERMS[0]}'
        for year in years
        for place in places
    ]


def _variant_queries(years: list[int]) -> list[str]:
    places = [names[0] for names in PRIORITY_PLACES.values()]
    queries = [f'"{p}" "{t}" {years[0]}' for t in EVENT_TERMS[1:] for p in places]
    queries += [f'"Nigeria" "hackathon" {o} {years[0]}' for o in OUTCOME_TERMS]
    return queries


def _national_queries(years: list[int]) -> list[str]:
    others = [s for s in NIGERIAN_STATES if s not in PRIORITY_PLACES]
    return [f'"{state} State" "hackathon" {years[0]}' for state in others]


def generate(
    limit: int = 40, years: list[int] | None = None, yields: dict[str, int] | None = None
) -> list[str]:
    """Interleave three priority-to-one so other states are never starved.

    `yields` maps already-run queries to new sources found; barren ones go last.
    """
    years = years or YEARS
    priority = _priority_queries(years) + _variant_queries(years)
    national = _national_queries(years)
    chunks = [priority[i : i + 3] for i in range(0, len(priority), 3)]
    ordered = [
        q
        for chunk, other in zip_longest(chunks, national, fillvalue=None)
        for q in [*(chunk or []), *([other] if other else [])]
    ]
    yields = yields or {}
    ordered.sort(key=lambda q: yields.get(q) == 0)  # stable: keeps priority order
    return ordered[:limit]


def event_queries(name: str) -> list[str]:
    """Find the entries of one known event."""
    terms = ["projects", "teams", "finalists", "winners", "demo day", "submissions", "judges"]
    return [f'"{name}" {term}' for term in terms]
