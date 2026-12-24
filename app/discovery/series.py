"""Hackathons that come back every year, and how to read an edition out of a name."""

import re

# name -> other ways people write it. Add a series here to have it searched and grouped.
SERIES = {
    "Hackaholics": ["Wema Bank Hackaholics", "Wema Hackaholics", "ALAT Hackaholics"],
    "Cavista Hackathon": ["Cavista Holdings Hackathon", "Cavista Annual Hackathon"],
    "HSIL Hackathon": ["Harvard HSIL Hackathon", "HSIL Hackathon Nigeria"],
    "DSN Hackathon": ["Data Science Nigeria Hackathon"],
    "MSN Hackathon": [],
    "Zura Hack": [],
    "Zenith Bank Zecathon": ["Zecathon", "Zenathon", "Zenith Tech Fair Hackathon"],
    "GTCO HabariPay Squad Hackathon": ["Squad Hackathon", "HabariPay Squad Hackathon"],
    "3MTT Hackathon": ["3MTT Regional Hackathon"],
}
_EDITION = re.compile(r"[\s:,\-–]+(?:((?:19|20)\d\d)|(\d{1,2}\.\d)|(\d{1,2})|([IVX]{1,4}))$")


def split_name(name: str) -> tuple[str, str | None, int | None]:
    """'Wema Hackaholics 6.0' -> ('Hackaholics', '6.0', None). Returns series, number, year."""
    series, number, year = " ".join(name.split()), None, None
    while match := _EDITION.search(series):
        in_year, dotted, plain, roman = match.groups()
        year = year or (int(in_year) if in_year else None)
        number = number or dotted or (f"{plain}.0" if plain else None) or roman
        series = series[: match.start()]
    series = re.sub(r"\s*\((?:19|20)\d\d\)", "", series)
    known = {a.casefold(): key for key, others in SERIES.items() for a in [key, *others]}
    return known.get(series.casefold(), series), number, year
