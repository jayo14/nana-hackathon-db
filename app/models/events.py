import uuid
from datetime import date

from sqlalchemy import CheckConstraint, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Record, fk, str_enum
from app.models.enums import EventFormat, NigeriaLink


class Organization(Record):
    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(index=True)
    org_type: Mapped[str | None]  # company, university, ngo, government, community
    website: Mapped[str | None]
    industry: Mapped[str | None]
    merged_into_id: Mapped[uuid.UUID | None] = fk("organizations")


class Location(Record):
    __tablename__ = "locations"

    venue: Mapped[str | None]
    city: Mapped[str | None]
    state: Mapped[str | None] = mapped_column(index=True)  # one of the 36 states or FCT
    country: Mapped[str] = mapped_column(default="Nigeria")


class Hackathon(Record):
    """The recurring competition, not any single occurrence of it."""

    __tablename__ = "hackathons"

    name: Mapped[str] = mapped_column(index=True)
    aliases: Mapped[list[str]] = mapped_column(default=list, server_default="{}")
    organizer_id: Mapped[uuid.UUID | None] = fk("organizations")
    website: Mapped[str | None]
    first_known_year: Mapped[int | None]
    recurrence: Mapped[str | None]  # annual, biannual, irregular
    focus: Mapped[str | None]


class Edition(Record):
    __tablename__ = "editions"
    __table_args__ = (
        UniqueConstraint("hackathon_id", "label"),
        CheckConstraint(
            "end_date IS NULL OR start_date IS NULL OR end_date >= start_date", "dates"
        ),
        CheckConstraint("reported_submission_count >= 0", "submission_count"),
    )

    hackathon_id: Mapped[uuid.UUID] = fk("hackathons")
    label: Mapped[str]  # "7.0", "2026"
    year: Mapped[int] = mapped_column(index=True)
    start_date: Mapped[date | None]
    end_date: Mapped[date | None]
    registration_deadline: Mapped[date | None]
    submission_deadline: Mapped[date | None]
    location_id: Mapped[uuid.UUID | None] = fk("locations")
    event_format: Mapped[EventFormat] = mapped_column(
        str_enum(EventFormat), default=EventFormat.UNKNOWN
    )
    nigeria_link: Mapped[NigeriaLink] = mapped_column(str_enum(NigeriaLink))
    theme: Mapped[str | None] = mapped_column(Text)
    participant_count: Mapped[int | None]
    # Lets the API show "8 of 20 entries found" instead of implying 8 is all of them.
    reported_submission_count: Mapped[int | None]


class EditionOrganization(Record):
    __tablename__ = "edition_organizations"
    __table_args__ = (UniqueConstraint("edition_id", "organization_id", "role"),)

    edition_id: Mapped[uuid.UUID] = fk("editions")
    organization_id: Mapped[uuid.UUID] = fk("organizations")
    role: Mapped[str]  # host, co_host, sponsor, partner


class ChallengeTrack(Record):
    __tablename__ = "challenge_tracks"
    __table_args__ = (UniqueConstraint("edition_id", "name"),)

    edition_id: Mapped[uuid.UUID] = fk("editions")
    name: Mapped[str]
    description: Mapped[str | None] = mapped_column(Text)
