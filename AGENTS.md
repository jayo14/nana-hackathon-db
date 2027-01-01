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

## When the owner chooses an idea

When the owner says they will go forward with an idea for a hackathon, make a chosen idea dossier without being asked. It is one document the owner can edit, in four parts:

1. Registration: every field on the registration form with the exact value to enter, checked on the live form where possible. Flag fields you could not see or fill, eligibility rules, and any step that accepts terms or submits, which stays the owner's.
2. The idea as chosen: the problem, who has it, what the idea does, and why it won over the other ideas, with their scores.
3. One-page PRD: stack, core flow, data model, MVP scope and what is left out, with a flow diagram.
4. Presentation: what to show, a timed demo script, what to centre on, likely judge questions with answers, claims never to make, and research on the judges. Label anything inferred.

Link the dossier from that hackathon's record in `nana-data/`, not from public files, because the choice is private.

## Before committing

Run `uv run ruff check .` and `uv run pytest -q`. The tests need PostgreSQL; set `NHI_TEST_DATABASE_URL` to an empty test database. Do not push unless the owner asks.
