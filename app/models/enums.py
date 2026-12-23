from enum import StrEnum


class ReviewState(StrEnum):
    """Publication state of a record. Readers only ever see APPROVED."""

    CANDIDATE = "candidate"
    APPROVED = "approved"
    REJECTED = "rejected"
    MERGED = "merged"
    UNRESOLVED = "unresolved"


class VerificationStatus(StrEnum):
    """How well the evidence supports a claim. Independent of confidence."""

    VERIFIED = "verified"
    CORROBORATED = "corroborated"
    SELF_REPORTED = "self_reported"
    UNVERIFIED = "unverified"
    CONFLICTING = "conflicting"


class SourceAuthority(StrEnum):
    OFFICIAL = "official"  # organiser announcement or results
    INDEPENDENT = "independent"  # news, university report, community site
    PERSONAL = "personal"  # participant, judge or organiser personal post
    REPOSITORY = "repository"
    SEARCH_RESULT = "search_result"  # snippet only, nothing retrieved


class Stance(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"


class PlacementType(StrEnum):
    OVERALL = "overall"
    CATEGORY = "category"
    TRACK = "track"
    FINALIST = "finalist"
    HONOURABLE_MENTION = "honourable_mention"
    PARTICIPANT = "participant"
    UNKNOWN = "unknown"


RANKED_PLACEMENTS = (PlacementType.OVERALL, PlacementType.CATEGORY, PlacementType.TRACK)


class EventFormat(StrEnum):
    PHYSICAL = "physical"
    VIRTUAL = "virtual"
    HYBRID = "hybrid"
    UNKNOWN = "unknown"


class NigeriaLink(StrEnum):
    """Keeps Nigerian events apart from international ones with Nigerians in them."""

    HELD_IN_NIGERIA = "held_in_nigeria"
    NIGERIAN_HOSTED_ONLINE = "nigerian_hosted_online"
    INTERNATIONAL_WITH_PARTICIPATION = "international_with_participation"


class Maturity(StrEnum):
    CONCEPT = "concept"
    PROTOTYPE = "prototype"
    FUNCTIONAL_DEMO = "functional_demo"
    WORKING_PRODUCT = "working_product"
    DEPLOYED_PRODUCT = "deployed_product"
    COMMERCIALLY_ACTIVE = "commercially_active"
    UNKNOWN = "unknown"


class PrizeState(StrEnum):
    ANNOUNCED = "announced"
    AWARDED = "awarded"
    UNKNOWN = "unknown"


class ReviewTaskKind(StrEnum):
    DUPLICATE = "duplicate"
    CONFLICT = "conflict"
    EVIDENCE_REQUEST = "evidence_request"
    CANDIDATE = "candidate"


class TaskStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class CandidateState(StrEnum):
    PENDING = "pending"
    PROMOTED = "promoted"
    REJECTED = "rejected"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    RETRYING = "retrying"
    FAILED = "failed"


class Role(StrEnum):
    READER = "reader"
    RESEARCHER = "researcher"
    REVIEWER = "reviewer"
    ADMIN = "admin"
