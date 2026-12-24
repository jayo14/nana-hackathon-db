import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, Numeric, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Record, fk, str_enum
from app.models.enums import Maturity, PlacementType, PrizeState


class Project(Record):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(index=True)
    summary: Mapped[str | None] = mapped_column(Text)
    problem: Mapped[str | None] = mapped_column(Text)
    solution: Mapped[str | None] = mapped_column(Text)
    target_users: Mapped[str | None]
    domains: Mapped[list[str]] = mapped_column(default=list, server_default="{}")
    technologies: Mapped[list[str]] = mapped_column(default=list, server_default="{}")
    has_hardware: Mapped[bool | None]  # NULL means unknown, not "no"
    maturity: Mapped[Maturity] = mapped_column(str_enum(Maturity), default=Maturity.UNKNOWN)
    merged_into_id: Mapped[uuid.UUID | None] = fk("projects")


class ProjectArtifact(Record):
    __tablename__ = "project_artifacts"
    __table_args__ = (UniqueConstraint("project_id", "url"),)

    project_id: Mapped[uuid.UUID] = fk("projects")
    kind: Mapped[str]  # repository, demo, pitch_deck, video, documentation
    url: Mapped[str]


class Submission(Record):
    """One entry into one edition: a project, or a team whose project isn't known yet."""

    __tablename__ = "submissions"
    __table_args__ = (
        UniqueConstraint("edition_id", "project_id"),
        CheckConstraint("project_id IS NOT NULL OR team_id IS NOT NULL", "entry_is_identified"),
        Index(
            "uq_submissions_edition_team_without_project",
            "edition_id",
            "team_id",
            unique=True,
            postgresql_where=text("project_id IS NULL"),
        ),
    )

    edition_id: Mapped[uuid.UUID] = fk("editions")
    project_id: Mapped[uuid.UUID | None] = fk("projects")
    team_id: Mapped[uuid.UUID | None] = fk("teams")
    track_id: Mapped[uuid.UUID | None] = fk("challenge_tracks")


class Result(Record):
    __tablename__ = "results"
    __table_args__ = (
        CheckConstraint("rank IS NULL OR rank >= 1", "rank_positive"),
        CheckConstraint(
            "rank IS NULL OR placement_type IN ('overall', 'category', 'track')",
            "rank_only_when_ranked",
        ),
        CheckConstraint(
            "placement_type != 'category' OR category IS NOT NULL", "category_is_named"
        ),
    )

    submission_id: Mapped[uuid.UUID] = fk("submissions")
    placement_type: Mapped[PlacementType] = mapped_column(str_enum(PlacementType))
    rank: Mapped[int | None]
    category: Mapped[str | None]
    win_reason: Mapped[str | None]


class Prize(Record):
    __tablename__ = "prizes"
    __table_args__ = (
        CheckConstraint("amount IS NULL OR amount >= 0", "amount_positive"),
        CheckConstraint("amount IS NULL OR currency IS NOT NULL", "amount_needs_currency"),
    )

    result_id: Mapped[uuid.UUID] = fk("results")
    kind: Mapped[str] = mapped_column(default="cash")  # cash, in_kind, incubation, investment
    amount: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    currency: Mapped[str | None]
    description: Mapped[str | None]
    state: Mapped[PrizeState] = mapped_column(str_enum(PrizeState), default=PrizeState.UNKNOWN)
