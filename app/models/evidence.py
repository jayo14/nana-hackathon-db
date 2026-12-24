import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Entity, fk, str_enum
from app.models.enums import SourceAuthority, Stance, VerificationStatus


class Source(Entity):
    __tablename__ = "sources"

    url: Mapped[str]
    canonical_url: Mapped[str] = mapped_column(unique=True)
    title: Mapped[str | None]
    platform: Mapped[str]
    publisher_domain: Mapped[str]
    authority: Mapped[SourceAuthority] = mapped_column(str_enum(SourceAuthority))
    published_at: Mapped[date | None]
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    observation_count: Mapped[int] = mapped_column(default=1)
    excerpt: Mapped[str | None] = mapped_column(Text)
    content_text: Mapped[str | None] = mapped_column(Text)  # only where retention is permitted
    content_hash: Mapped[str | None]
    # When the page was last retrieved, or last queued for it.
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieval_status: Mapped[str] = mapped_column(default="not_fetched")


class Claim(Entity):
    """A single fact about a single record, with its own verification state."""

    __tablename__ = "claims"
    __table_args__ = (UniqueConstraint("subject_type", "subject_id", "predicate", "value_hash"),)

    subject_type: Mapped[str]
    subject_id: Mapped[uuid.UUID] = mapped_column(index=True)
    predicate: Mapped[str]
    value: Mapped[dict] = mapped_column(JSONB)
    value_hash: Mapped[str]
    status: Mapped[VerificationStatus] = mapped_column(
        str_enum(VerificationStatus), default=VerificationStatus.UNVERIFIED
    )
    confidence: Mapped[float] = mapped_column(default=0.0)
    retracted: Mapped[bool] = mapped_column(default=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[str | None]


class ClaimEvidence(Entity):
    __tablename__ = "claim_evidence"
    __table_args__ = (UniqueConstraint("claim_id", "source_id", "stance"),)

    claim_id: Mapped[uuid.UUID] = fk("claims")
    source_id: Mapped[uuid.UUID] = fk("sources")
    stance: Mapped[Stance] = mapped_column(str_enum(Stance), default=Stance.SUPPORTS)
    excerpt: Mapped[str | None] = mapped_column(Text)


class ClaimRevision(Entity):
    """Append-only history: what a claim said before each change."""

    __tablename__ = "claim_revisions"

    claim_id: Mapped[uuid.UUID] = fk("claims")
    previous: Mapped[dict] = mapped_column(JSONB)
    changed_by: Mapped[str]
    reason: Mapped[str | None]
