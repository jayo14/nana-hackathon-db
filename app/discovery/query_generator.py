"""Prioritised search queries. Deliberately not the full cross-product of the vocabulary."""

from datetime import date
from itertools import zip_longest

from app.discovery.series import SERIES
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
# Phrases that find events people attended in person.
ONSITE_TERMS = ["onsite hackathon", "in-person hackathon", "hackathon demo day"]
# Lagos is the main target, so it gets the most phrasings.
LAGOS_AREAS = ["Yaba", "Ikeja", "Lekki", "Victoria Island", "Unilag", "LASU", "Yabatech"]
# Long-running series go back further than this; raise it to dig deeper.
YEARS_BACK = 7


def _lagos_queries(years: list[int]) -> list[str]:
    queries = [f'"Lagos" "{EVENT_TERMS[0]}" {year} {OUTCOME_TERMS[0]}' for year in years]
    queries += [f'"Lagos" "{term}" {years[0]} winners' for term in ONSITE_TERMS]
    queries += [f'"{area}" hackathon {years[0]} winners' for area in LAGOS_AREAS]
    queries += [f'"Lagos" "{term}" {years[0]}' for term in EVENT_TERMS[1:]]
    return queries


def _series_queries(years: list[int], series: list[str]) -> list[str]:
    """Every edition of every recurring hackathon: newest years for all of them first."""
    return [f'"{name}" winners {year}' for year in years for name in series]


def _priority_queries(years: list[int]) -> list[str]:
    places = [p for state, names in PRIORITY_PLACES.items() if state != "Lagos" for p in names]
    queries = [
        f'"{place}" "{EVENT_TERMS[0]}" {year} {OUTCOME_TERMS[0]}'
        for year in years
        for place in places
    ]
    queries += [f'"Nigeria" "hackathon" {o} {years[0]}' for o in OUTCOME_TERMS]
    return queries


def _national_queries(years: list[int]) -> list[str]:
    others = [s for s in NIGERIAN_STATES if s not in PRIORITY_PLACES]
    return [f'"{state} State" "hackathon" {years[0]}' for state in others]


def generate(
    limit: int = 40,
    years: list[int] | None = None,
    yields: dict[str, int] | None = None,
    series: list[str] | None = None,
) -> list[str]:
    """Each round: two Lagos, two recurring-series, one other priority city, one other state.

    `yields` maps already-run queries to new sources found, least recently run first. Queries
    never run come first, then the ones run longest ago, so scheduled runs work through the
    whole list; barren ones go last.
    """
    years = years or list(range(date.today().year, date.today().year - YEARS_BACK, -1))
    names = list(dict.fromkeys([*SERIES, *(series or [])]))
    streams = [
        (_lagos_queries(years), 2),
        (_series_queries(years, names), 2),
        (_priority_queries(years), 1),
        (_national_queries(years), 1),
    ]
    rounds = zip_longest(*[[q[i : i + n] for i in range(0, len(q), n)] for q, n in streams])
    ordered = list(dict.fromkeys(q for turn in rounds for chunk in turn for q in chunk or []))
    yields = yields or {}
    age = {query: i for i, query in enumerate(yields, start=1)}
    ordered.sort(key=lambda q: (yields.get(q) == 0, age.get(q, 0)))  # stable otherwise
    return ordered[:limit]


def series_tags(series: list[str] | None = None) -> list[str]:
    """The hashtag each recurring hackathon would be posted under."""
    names = list(dict.fromkeys([*SERIES, *(series or [])]))
    return ["#" + "".join(c for c in name if c.isalnum()) for name in names]


def linkedin_queries(
    tags: list[str], yields: dict[str, int] | None = None, limit: int = 20
) -> list[str]:
    """Tags and places to search LinkedIn posts for, the longest unrun first."""
    year = date.today().year
    queries = [f"{tag} winners" for tag in tags]
    queries += [f"Lagos hackathon winners {y}" for y in range(year, year - 3, -1)]
    queries += [f"{area} hackathon we won" for area in ["Lagos", *LAGOS_AREAS[:3]]]
    queries += [f"{places[0]} hackathon winners {year}" for places in PRIORITY_PLACES.values()]
    age = {query: i for i, query in enumerate(yields or {}, start=1)}
    return sorted(dict.fromkeys(queries), key=lambda q: age.get(q, 0))[:limit]


def x_queries(series: list[str] | None = None, tags: list[str] | None = None) -> list[str]:
    """Searches in X's query language, under its 1,024 character limit.

    Each tag is its own query, so what has been read for it stays known as the tags change.
    """
    won = '(winner OR winners OR won OR "1st place" OR "first place" OR finalists)'
    names = list(dict.fromkeys([*SERIES, *(series or [])]))
    aliases = [a for name in names for a in [name, *SERIES.get(name, [])]]
    queries = [
        f"hackathon (Lagos OR Yaba OR Ikeja OR Lekki) {won} -is:retweet",
        f'hackathon (Abuja OR "Port Harcourt" OR Enugu OR Ogun) {won} -is:retweet',
    ]
    group: list[str] = []
    for alias in aliases:
        if group and len(" OR ".join([*group, f'"{alias}"'])) > 350:
            queries.append(f"({' OR '.join(group)}) {won} -is:retweet")
            group = []
        group.append(f'"{alias}"')
    queries.append(f"({' OR '.join(group)}) {won} -is:retweet")
    return queries + [f"{tag} -is:retweet" for tag in tags or []]


def event_queries(name: str) -> list[str]:
    """Find the entries of one known event."""
    terms = ["projects", "teams", "finalists", "winners", "demo day", "submissions", "judges"]
    return [f'"{name}" {term}' for term in terms]
