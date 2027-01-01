# Instructions for agents

This repository is public. It stores sourced hackathon records for Nana, the hackathon strategy skill.

## Recording an event or result

- Nigerian events go in `data/collection/events/`, one file per series. Results from elsewhere go in `data/collection/global/`. Copy the format of an existing file.
- Every edition, entry, result and prize needs a source key and an exact quote from that source.
- Add a result only after reading an organiser, official or independent page. A participant's own word is not enough.
- Keep people's names out of these files. They belong in `people.json`, which Git ignores.
- List missing facts under `unknown` and disagreements under `conflicts`. Never guess.
- An event that has not happened yet gets an edition with an empty `entries` list.
- When results come out, update that edition instead of adding a second file.

## Keep private

- `nana-data/` holds the owner's ideas, choices and predictions. Never commit it or copy from it into public files.
- Nana's tracking workflow is in the skill's `references/hackathon-tracking.md`.

## Before committing

Run `uv run ruff check .` and `uv run pytest -q`. The tests need PostgreSQL; set `NHI_TEST_DATABASE_URL` to an empty test database. Do not push unless the owner asks.
