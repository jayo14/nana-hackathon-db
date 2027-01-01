# Instructions for agents

This repository is public. It stores sourced hackathon records for Nana, the hackathon strategy skill.

## Keep `continue.md` current

`continue.md` is the private handover file, so work can carry on in another chat, tool or computer.

- Read it before starting, if it exists.
- Update it before finishing any task that changes a decision, score, next step, file, contact or result. Do this without being asked.
- Change the affected sections and the "Last updated" date, then add one line to its log. Keep it short: replace old facts instead of piling up new ones.
- Record only what was said, done or checked. Mark anything unconfirmed.
- Never commit it or copy from it into public files. If it is missing, ask the owner before creating a new one.

## Recording an event or result

- Nigerian events go in `data/collection/events/`, one file per series. Results from elsewhere go in `data/collection/global/`. Copy the format of an existing file.
- Every edition, entry, result and prize needs a source key and an exact quote from that source.
- Add a result only after reading an organiser, official or independent page. A participant's own word is not enough.
- Keep people's names out of these files. They belong in `people.json`, which Git ignores.
- List missing facts under `unknown` and disagreements under `conflicts`. Never guess.
- An event that has not happened yet gets an edition with an empty `entries` list.
- When results come out, update that edition instead of adding a second file.

## Keep private

- `continue.md` and `hsil-2027.md` hold private plans. Never commit them. In a fresh clone, add them and `nana-data/` to `.git/info/exclude` first.
- `nana-data/` holds the owner's ideas, choices and predictions. Never commit it or copy from it into public files.
- Nana's tracking workflow is in the skill's `references/hackathon-tracking.md`.

## Before committing

Run `uv run ruff check .` and `uv run pytest -q`. The tests need PostgreSQL; set `NHI_TEST_DATABASE_URL` to an empty test database. Do not push unless the owner asks.
