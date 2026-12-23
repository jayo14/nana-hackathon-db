import shutil

from sqlalchemy import func, select

from app.models import RECORD_TYPES, Claim, Person, ReviewTask
from app.models.enums import ReviewState, ReviewTaskKind, VerificationStatus
from app.pilot.dataset import DEFAULT_DIR
from app.pilot.loader import load


def _public_copy(tmp_path):
    shutil.copytree(DEFAULT_DIR / "events", tmp_path / "events")
    return tmp_path


def test_reference_set_loads_as_linked_candidates(db, tmp_path):
    counts = load(db, _public_copy(tmp_path))

    assert counts["hackathon"] == 10
    assert counts["submission"] > 80 and counts["result"] > 40
    for model in RECORD_TYPES.values():
        states = set(db.scalars(select(model.review_state)))
        assert states <= {ReviewState.CANDIDATE}, model.__name__
    assert db.scalar(select(func.count()).select_from(Person)) == 0


def test_disagreements_become_conflicts(db, tmp_path):
    load(db, _public_copy(tmp_path))

    disputed = db.scalars(select(Claim).where(Claim.predicate == "prize_pool")).all()
    assert len(disputed) == 2
    assert {c.status for c in disputed} == {VerificationStatus.CONFLICTING}
    assert db.scalar(select(func.count()).where(ReviewTask.kind == ReviewTaskKind.CONFLICT))


def test_loading_twice_adds_nothing(db, tmp_path):
    directory = _public_copy(tmp_path)
    load(db, directory)
    assert load(db, directory) == {"events_already_loaded": 10}
