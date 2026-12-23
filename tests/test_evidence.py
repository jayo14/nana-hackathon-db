import pytest

from app.core.errors import RuleViolation
from app.models import ClaimRevision, Person, ReviewTask
from app.models.enums import SourceAuthority as A
from app.models.enums import VerificationStatus as VS
from app.services import evidence


def person(db) -> Person:
    record = Person(name="Test Person")
    db.add(record)
    db.flush()
    return record


def claim_on(db, record, sources, predicate="exists", value=None):
    return evidence.add_claim(
        db,
        subject_type="person",
        subject_id=record.id,
        predicate=predicate,
        value=value if value is not None else {"exists": True},
        source_ids=[s.id for s in sources],
        actor="tester",
    )


def source(db, url, authority):
    return evidence.add_source(db, url, authority=authority)


def test_same_url_is_one_source_observed_twice(db):
    first = source(db, "https://www.example.com/a/?utm_source=x", A.INDEPENDENT)
    again = source(db, "http://example.com/a", A.INDEPENDENT)
    assert first.id == again.id and again.observation_count == 2


def test_restricted_platform_content_is_not_stored(db):
    s = evidence.add_source(
        db, "https://www.linkedin.com/posts/abc", authority=A.PERSONAL, content_text="full post"
    )
    assert s.content_text is None


def test_two_personal_posts_do_not_corroborate(db):
    record = person(db)
    posts = [source(db, f"https://linkedin.com/posts/{i}", A.PERSONAL) for i in range(2)]
    claim = claim_on(db, record, posts)
    for status in (VS.VERIFIED, VS.CORROBORATED):
        with pytest.raises(RuleViolation):
            evidence.set_status(db, claim.id, status, "rev")
    evidence.set_status(db, claim.id, VS.SELF_REPORTED, "rev")
    assert record.verification_status == VS.SELF_REPORTED


def test_search_snippet_supports_nothing(db):
    claim = claim_on(db, person(db), [source(db, "https://a.ng/x", A.SEARCH_RESULT)])
    with pytest.raises(RuleViolation):
        evidence.set_status(db, claim.id, VS.SELF_REPORTED, "rev")


def test_official_source_or_two_publishers_can_verify(db):
    official = claim_on(db, person(db), [source(db, "https://host.ng/results", A.OFFICIAL)])
    assert evidence.set_status(db, official.id, VS.VERIFIED, "rev").status == VS.VERIFIED
    two = [source(db, f"https://{d}/story", A.INDEPENDENT) for d in ("one.com.ng", "two.com.ng")]
    claim = claim_on(db, person(db), two)
    assert evidence.set_status(db, claim.id, VS.VERIFIED, "rev").status == VS.VERIFIED


def test_conflict_keeps_both_values_and_history(db):
    record = person(db)
    official = source(db, "https://host.ng/results", A.OFFICIAL)
    first = claim_on(db, record, [official], "city", {"city": "Enugu"})
    evidence.set_status(db, first.id, VS.VERIFIED, "rev")
    second = claim_on(db, record, [official], "city", {"city": "Lagos"})

    assert first.status == second.status == VS.CONFLICTING
    assert first.value == {"city": "Enugu"}
    assert db.query(ReviewTask).count() == 1
    assert db.query(ClaimRevision).filter_by(claim_id=first.id).count() == 2
    with pytest.raises(RuleViolation):
        evidence.set_status(db, second.id, VS.VERIFIED, "rev")
    evidence.retract(db, first.id, "rev", "organiser corrected the venue")
    assert evidence.set_status(db, second.id, VS.VERIFIED, "rev").status == VS.VERIFIED


def test_claim_without_source_is_refused(db):
    with pytest.raises(RuleViolation):
        claim_on(db, person(db), [])


def test_repository_cannot_independently_back_a_placement(db):
    record = person(db)
    sources = [
        source(db, "https://github.com/team/repo", A.REPOSITORY),
        source(db, "https://news.com.ng/story", A.INDEPENDENT),
    ]
    claim = claim_on(db, record, sources, "placement", {"placement_type": "overall", "rank": 1})
    with pytest.raises(RuleViolation):
        evidence.check_status_allowed(db, claim, VS.CORROBORATED, None)
