"""Create payloads. Every one must name the sources that back the record."""

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import EventFormat, Maturity, NigeriaLink, PlacementType, PrizeState

STATES = (
    "Abia Adamawa Akwa_Ibom Anambra Bauchi Bayelsa Benue Borno Cross_River Delta Ebonyi Edo "
    "Ekiti Enugu FCT Gombe Imo Jigawa Kaduna Kano Katsina Kebbi Kogi Kwara Lagos Nasarawa "
    "Niger Ogun Ondo Osun Oyo Plateau Rivers Sokoto Taraba Yobe Zamfara"
)
NIGERIAN_STATES = [s.replace("_", " ") for s in STATES.split()]
PRIORITY_STATES = ["Lagos", "FCT", "Enugu", "Rivers", "Ogun"]


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_ids: list[uuid.UUID] = Field(min_length=1)
    excerpt: str | None = Field(None, description="The passage in the source that says this")


class OrganizationCreate(Create):
    name: str = Field(min_length=1)
    org_type: str | None = None
    website: str | None = None
    industry: str | None = None


class LocationCreate(Create):
    venue: str | None = None
    city: str | None = None
    state: str | None = None
    country: str = "Nigeria"


class HackathonCreate(Create):
    name: str = Field(min_length=1)
    aliases: list[str] = []
    organizer_id: uuid.UUID | None = None
    website: str | None = None
    first_known_year: int | None = Field(None, ge=1990, le=2100)
    recurrence: str | None = None
    focus: str | None = None


class EditionCreate(Create):
    hackathon_id: uuid.UUID
    label: str = Field(min_length=1)
    year: int = Field(ge=1990, le=2100)
    start_date: date | None = None
    end_date: date | None = None
    registration_deadline: date | None = None
    submission_deadline: date | None = None
    location_id: uuid.UUID | None = None
    event_format: EventFormat = EventFormat.UNKNOWN
    nigeria_link: NigeriaLink
    theme: str | None = None
    participant_count: int | None = Field(None, ge=0)
    reported_submission_count: int | None = Field(None, ge=0)


class EditionOrganizationCreate(Create):
    edition_id: uuid.UUID
    organization_id: uuid.UUID
    role: str


class ChallengeTrackCreate(Create):
    edition_id: uuid.UUID
    name: str = Field(min_length=1)
    description: str | None = None


class PersonCreate(Create):
    name: str = Field(min_length=1)
    headline: str | None = None
    organization_id: uuid.UUID | None = None


class TeamCreate(Create):
    name: str = Field(min_length=1)


class TeamMembershipCreate(Create):
    team_id: uuid.UUID
    person_id: uuid.UUID
    role: str | None = None


class JudgingAssignmentCreate(Create):
    edition_id: uuid.UUID
    person_id: uuid.UUID
    track_id: uuid.UUID | None = None
    role: str = "judge"


class ProjectCreate(Create):
    name: str = Field(min_length=1)
    summary: str | None = None
    problem: str | None = None
    solution: str | None = None
    target_users: str | None = None
    domains: list[str] = []
    technologies: list[str] = []
    has_hardware: bool | None = None
    maturity: Maturity = Maturity.UNKNOWN


class ProjectArtifactCreate(Create):
    project_id: uuid.UUID
    kind: str
    url: str = Field(pattern=r"^https?://")


class SubmissionCreate(Create):
    edition_id: uuid.UUID
    project_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    track_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def names_an_entrant(self):
        if not (self.project_id or self.team_id):
            raise ValueError("A submission needs a project or a team")
        return self


class ResultCreate(Create):
    submission_id: uuid.UUID
    placement_type: PlacementType
    rank: int | None = Field(None, ge=1)
    category: str | None = None
    win_reason: str | None = None


class PrizeCreate(Create):
    result_id: uuid.UUID
    kind: str = "cash"
    amount: Decimal | None = Field(None, ge=0, max_digits=16, decimal_places=2)
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")
    description: str | None = None
    state: PrizeState = PrizeState.UNKNOWN


CREATE_SCHEMAS: dict[str, type[Create]] = {
    "organization": OrganizationCreate,
    "location": LocationCreate,
    "hackathon": HackathonCreate,
    "edition": EditionCreate,
    "edition_organization": EditionOrganizationCreate,
    "challenge_track": ChallengeTrackCreate,
    "person": PersonCreate,
    "team": TeamCreate,
    "team_membership": TeamMembershipCreate,
    "judging_assignment": JudgingAssignmentCreate,
    "project": ProjectCreate,
    "project_artifact": ProjectArtifactCreate,
    "submission": SubmissionCreate,
    "result": ResultCreate,
    "prize": PrizeCreate,
}
