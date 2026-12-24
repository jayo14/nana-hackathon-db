"""What the model may return. Every item carries the passage that supports it."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

_EXCERPT = "A passage copied verbatim from the page that states this"


class EventCandidate(BaseModel):
    name: str
    year: int | None = None
    start_date: date | None = None
    end_date: date | None = None
    city: str | None = None
    state: str | None = None
    event_format: Literal["physical", "virtual", "hybrid"] | None = None
    held_in_nigeria: bool | None = Field(
        None, description="True only if the page says people attended in Nigeria"
    )
    organiser_names: list[str] = []
    evidence_excerpt: str = Field(description=_EXCERPT)


class JudgeCandidate(BaseModel):
    name: str
    event_name: str
    role: Literal["judge", "mentor", "speaker", "evaluator"]
    organisation: str | None = None
    evidence_excerpt: str = Field(description=_EXCERPT)


class ProjectCandidate(BaseModel):
    name: str
    event_name: str | None = None
    team_name: str | None = None
    member_names: list[str] = []
    problem: str | None = None
    solution: str | None = None
    technologies: list[str] = []
    repository_url: str | None = None
    evidence_excerpt: str = Field(description=_EXCERPT)


class ResultCandidate(BaseModel):
    event_name: str
    project_or_team: str
    placement_type: Literal[
        "overall", "category", "track", "finalist", "honourable_mention", "participant", "unknown"
    ]
    rank: int | None = None
    category: str | None = None
    prize_amount: float | None = None
    prize_currency: str | None = None
    prize_description: str | None = None
    win_reason: str | None = Field(
        None,
        description="Why it won or what set it apart, copied verbatim from what the page quotes "
        "a judge, organiser or the winner as saying. Empty if the page does not say.",
    )
    evidence_excerpt: str = Field(description=_EXCERPT)


class Extraction(BaseModel):
    events: list[EventCandidate] = []
    judges: list[JudgeCandidate] = []
    projects: list[ProjectCandidate] = []
    results: list[ResultCandidate] = []
