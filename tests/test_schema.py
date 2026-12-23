import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Edition, Hackathon, Project, Result, Submission
from app.models.enums import NigeriaLink, PlacementType


def make_submission(db) -> Submission:
    hackathon = Hackathon(name="Schema Test Hackathon")
    project = Project(name="Schema Test Project")
    db.add_all([hackathon, project])
    db.flush()
    edition = Edition(
        hackathon_id=hackathon.id,
        label="1",
        year=2025,
        nigeria_link=NigeriaLink.HELD_IN_NIGERIA,
    )
    db.add(edition)
    db.flush()
    submission = Submission(edition_id=edition.id, project_id=project.id)
    db.add(submission)
    db.flush()
    return submission


@pytest.mark.parametrize(
    "fields",
    [
        {"placement_type": PlacementType.FINALIST, "rank": 1},
        {"placement_type": PlacementType.CATEGORY, "rank": 1},  # category unnamed
        {"placement_type": PlacementType.OVERALL, "rank": 0},
    ],
)
def test_impossible_results_are_rejected_by_the_database(db, fields):
    submission = make_submission(db)
    db.add(Result(submission_id=submission.id, **fields))
    with pytest.raises(IntegrityError):
        db.flush()


def test_project_enters_an_edition_only_once(db):
    first = make_submission(db)
    db.add(Submission(edition_id=first.edition_id, project_id=first.project_id))
    with pytest.raises(IntegrityError):
        db.flush()
