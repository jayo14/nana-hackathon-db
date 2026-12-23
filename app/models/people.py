import uuid

from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Entity, Record, fk


class Person(Record):
    """Public professional identity only. No phone, address or personal email."""

    __tablename__ = "people"

    name: Mapped[str] = mapped_column(index=True)
    headline: Mapped[str | None]
    organization_id: Mapped[uuid.UUID | None] = fk("organizations")
    merged_into_id: Mapped[uuid.UUID | None] = fk("people")


class EntityIdentifier(Entity):
    """Handle, profile URL or external ID. One identifier belongs to one entity."""

    __tablename__ = "entity_identifiers"
    __table_args__ = (UniqueConstraint("platform", "value"),)

    entity_type: Mapped[str]
    entity_id: Mapped[uuid.UUID] = mapped_column(index=True)
    platform: Mapped[str]  # github, linkedin, x, instagram, website
    value: Mapped[str]  # normalised handle or URL
    url: Mapped[str | None]
    source_id: Mapped[uuid.UUID] = fk("sources")


class Team(Record):
    __tablename__ = "teams"

    name: Mapped[str] = mapped_column(index=True)
    merged_into_id: Mapped[uuid.UUID | None] = fk("teams")


class TeamMembership(Record):
    __tablename__ = "team_memberships"
    __table_args__ = (UniqueConstraint("team_id", "person_id"),)

    team_id: Mapped[uuid.UUID] = fk("teams")
    person_id: Mapped[uuid.UUID] = fk("people")
    role: Mapped[str | None]


class JudgingAssignment(Record):
    __tablename__ = "judging_assignments"
    __table_args__ = (UniqueConstraint("edition_id", "person_id", "role"),)

    edition_id: Mapped[uuid.UUID] = fk("editions")
    person_id: Mapped[uuid.UUID] = fk("people")
    track_id: Mapped[uuid.UUID | None] = fk("challenge_tracks")
    role: Mapped[str] = mapped_column(default="judge")  # judge, mentor, speaker, evaluator
