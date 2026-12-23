from app.models.base import Base, Entity, Record
from app.models.events import (
    ChallengeTrack,
    Edition,
    EditionOrganization,
    Hackathon,
    Location,
    Organization,
)
from app.models.evidence import Claim, ClaimEvidence, ClaimRevision, Source
from app.models.people import (
    EntityIdentifier,
    JudgingAssignment,
    Person,
    Team,
    TeamMembership,
)
from app.models.projects import Prize, Project, ProjectArtifact, Result, Submission
from app.models.research import AuditLog, Candidate, MergeHistory, ResearchJob, ReviewTask

# Every canonical record type, keyed by the name used in claims, reviews and URLs.
RECORD_TYPES: dict[str, type[Record]] = {
    "organization": Organization,
    "location": Location,
    "hackathon": Hackathon,
    "edition": Edition,
    "edition_organization": EditionOrganization,
    "challenge_track": ChallengeTrack,
    "person": Person,
    "team": Team,
    "team_membership": TeamMembership,
    "judging_assignment": JudgingAssignment,
    "project": Project,
    "project_artifact": ProjectArtifact,
    "submission": Submission,
    "result": Result,
    "prize": Prize,
}

__all__ = [
    "RECORD_TYPES",
    "AuditLog",
    "Base",
    "Candidate",
    "ChallengeTrack",
    "Claim",
    "ClaimEvidence",
    "ClaimRevision",
    "Edition",
    "EditionOrganization",
    "Entity",
    "EntityIdentifier",
    "Hackathon",
    "JudgingAssignment",
    "Location",
    "MergeHistory",
    "Organization",
    "Person",
    "Prize",
    "Project",
    "ProjectArtifact",
    "Record",
    "ResearchJob",
    "Result",
    "ReviewTask",
    "Source",
    "Submission",
    "Team",
    "TeamMembership",
]
