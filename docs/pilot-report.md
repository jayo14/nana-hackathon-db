# NHI pilot report, v0.1 (2026-12-23)

The reference set is built and loads into NHI. **The Tavily → Firecrawl → Claude pipeline has not
been run**, because this session has no keys for it. There are no precision or recall figures for
that pipeline, and nothing here shows how well extraction works.

## Reference set

On 2026-12-27 Zenith Zecathon moved out of the pilot set into `data/collection`, which now holds
all six editions from 2019. The row below is the pilot as it stood on 2026-12-23.

| Event | State | Editions | Entries | Placed | Prizes | Judges | Members | Conflicts |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| Zenith Zecathon | Lagos | 1 | 5 | 5 | 5 | 0 | 0 | 1 |
| Cavista | Lagos | 3 | 51 | 13 | 9 | 10 | 12 | 2 |
| Amala | Lagos | 1 | 2 | 1 | 1 | 4 | 3 | 0 |
| Startup Abuja | FCT | 1 | 13 | 13 | 13 | 0 | 0 | 1 |
| Abuja Hackathon | FCT | 1 | 3 | 3 | 0 | 0 | 0 | 0 |
| Enugu Campus | Enugu | 1 | 12 | 12 | 4 | 6 | 0 | 1 |
| PH Tech Expo | Rivers | 2 | 3 | 2 | 2 | 0 | 5 | 0 |
| Ogun Innovate | Ogun | 1 | 4 | 3 | 3 | 1 | 0 | 1 |
| Kaduna Agritech | Kaduna | 2 | 1 | 1 | 1 | 1 | 0 | 1 |
| HEAT | Kano | 1 | 2 | 2 | 0 | 1 | 5 | 1 |
| **Total** | | **14** | **96** | **55** | **38** | **23** | **25** | **8** |

"Members" counts include Devpost usernames. About 29 placed results cite one source and 29 cite
two or more (that count includes participation entries).

### How far to trust it

- One researcher (Claude), one pass, search and scrape tools. No second person has reviewed it.
- A script found all quotes in the saved search and scrape output. A match shows the text was
  returned by a tool, not that it proves the claim. Some quotes are only a heading such as
  "Finalist" or "Judges".
- It is not a census. GitHub shows Cavista repositories that are not in the set.
- Team-to-project links marked `link_inferred` are deductions.
- Startup Abuja and parts of Kaduna are pitch competitions as much as hackathons. Decide whether
  they count before measuring coverage.
- The assessment that asked for this pilot offered an independently researched set. That would be a
  stronger benchmark than one built by the same assistant that built the pipeline.

## Acceptance criteria against the reference set

| Criterion | State |
|---|---|
| Event, edition, host, location | event, edition and state for all 10; no organiser found for Abuja Hackathon |
| Judges | found for 6 of 10 events, usually partial |
| Winners and positions | gaps: HEAT 1st and 2nd, Abuja Hackathon positions, Cavista 2026 4th and 5th |
| Submissions | near-complete only for Cavista 2026 (27 of 27 in the gallery) and 2024 (17) |
| Team members linked | 25, in 4 events |
| Prizes attributed | 38 |
| Evidence for claims | every entry, result and prize cites a source |
| Conflicts flagged | 8 disputes loaded and marked conflicting |
| Duplicates | the loader's queue flagged ProximaCare / Proxima care and two judges spelled two ways |
| Unknowns explicit | listed per event in the files; **the database has no field for them** |
| No unsupported claims in approved records | untested: nothing has been approved |

## GitHub discovery (live, no key)

One repository search per event, using the event's name, up to 20 results.

| Event | Repositories | Reference entries matched by name |
|---|--:|--:|
| Amala | 20 | 1 of 2 |
| Cavista | 20 | 1 of 51 |
| Ogun Innovate | 11 | 1 of 4 |
| PH Tech Expo | 3 | 0 of 3 |
| Enugu Campus | 5 | 0 of 12 |
| Abuja Hackathon, HEAT, Zenith | 20 each | 0 |
| Kaduna Agritech | 1 | 0 of 1 |
| Startup Abuja | 0 | 0 of 13 |

Three of 96 matched. Two of those (Amala, EgoTrack) were added to the reference from GitHub in the
first place, so the independent figure is **1 of 94**. This is name matching on titles and
descriptions, not reading repositories. The PH winner's repository says "PHTechExpo", which the
full event name does not find. Search needs aliases.

## What the automated run will probably miss

5 of 55 placed results are sourced only to LinkedIn or Facebook. NHI deliberately does not crawl
those, so it cannot extract them from the page. They need manual submission or a search snippet.

## The five pre-checks

1. **Public repository.** A pattern scan of Git history found no secrets; only `.env.example` was
   ever committed, with local development defaults. The repository is still public, and the commit
   email is visible in its history.
2. **Git identity.** Commits are authored as jayo14. History on the remote was not rewritten.
3. **Real extraction.** Not done. Blocked on keys.
4. **Approval dependency.** Creating and linking candidates needs no approval: the whole set loads
   that way. Publishing is bottom-up: one result needs its parents approved first (organisation,
   hackathon, location, edition, team, project, submission). No unrelated records are needed.
5. **Deletion.** Designed in `data-deletion.md`. **Not built.**

## Problems found and fixed

- A result could not be recorded for a team whose project was unknown. Submissions now need a
  project or a team.
- Disagreeing counts and names were stored side by side without being flagged. They now are.

## Gaps left open

- No team count or unknown-field list on an edition.
- No way to mark a self-reported multiple-win claim separately from its evidence.
- One prize per result can't express mixed packages (cash plus credits) without several rows.

## Running the comparison

Needs `NHI_TAVILY_API_KEY`, `NHI_FIRECRAWL_API_KEY` and `ANTHROPIC_API_KEY`, and an empty
database, so the pipeline cannot see the answers.

```bash
export NHI_DATABASE_URL=postgresql+psycopg://nhi:nhi@localhost:5432/nhi_auto
uv run alembic upgrade head
uv run python -m app.pilot.run
```

It searches 4 queries per event, retrieves and extracts each new page, and reports precision floor
and recall separately for events, entrants, people and results, plus call counts. "Precision floor"
counts anything absent from the reference as unmatched; a person must judge those before calling
them hallucinations. Records per unit cost is the matched count divided by the providers' bills;
the script does not price calls.

## Research cost of the reference set

About 6 Firecrawl searches, 14 Firecrawl page retrievals and 19 Exa searches. Model usage was not
measured.
