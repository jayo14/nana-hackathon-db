from app.pilot.compare import compare

EVENTS = [
    {
        "id": "demo",
        "hackathon": {"name": "Demo Hackathon", "aliases": []},
        "editions": [
            {
                "label": "2025",
                "year": 2025,
                "entries": [
                    {
                        "team": "Team Ada",
                        "project": "Clinic",
                        "results": [{"type": "overall", "rank": 1}],
                    },
                    {"team": "Team Bit", "results": [{"type": "overall", "rank": 2}]},
                ],
            }
        ],
        "judges": [{"name": "Judge One"}],
    }
]


def test_scores_each_category_separately():
    candidates = [
        ("event", {"name": "The Demo Hackathon 2025", "year": 2025}),
        # Found by project name; the reference also knows the team name.
        (
            "result",
            {
                "event_name": "Demo Hackathon",
                "project_or_team": "Clinic",
                "placement_type": "overall",
                "rank": 1,
            },
        ),
        (
            "result",
            {
                "event_name": "Demo Hackathon",
                "project_or_team": "Invented",
                "placement_type": "overall",
                "rank": 3,
            },
        ),
        ("judge", {"name": "judge one", "event_name": "Demo Hackathon"}),
    ]

    scores = compare(EVENTS, candidates)

    assert scores["events"]["recall"] == 1.0
    assert scores["people"]["recall"] == 1.0
    assert scores["entrants"]["recall"] == 0.5
    assert scores["results"]["precision_floor"] == 0.5
    assert scores["results"]["not_in_reference"] == [("demo", "invented", "overall", 3)]


def test_wrong_rank_is_not_a_match():
    wrong = {
        "event_name": "Demo Hackathon",
        "project_or_team": "Ada",
        "placement_type": "overall",
        "rank": 2,
    }

    assert compare(EVENTS, [("result", wrong)])["results"]["found"] == 0
