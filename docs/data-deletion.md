# Correcting and erasing personal data

**Status: design only. NHI cannot erase a person today.** The API has no delete endpoint and
foreign keys restrict deletion. Do not collect personal data at scale until the steps below are
built and tested. Nigeria's Data Protection Act 2023 is likely to apply; a lawyer should confirm
the lawful basis, response deadlines and what must be kept. This document is not legal advice.

## Correction, which works today

| Need | How |
|---|---|
| Wrong value | `update` the record; a changed result or prize retracts the old claim |
| Wrong evidence | retract the claim |
| Two people merged by mistake | unmerge |
| Disputed value | add the other claim; both show as conflicting until a reviewer settles it |

Correction keeps the old value in `claim_revisions` and `audit_log`. That is right for accuracy
and wrong for erasure.

## Where a person's data can sit

| Place | What | Erasure action |
|---|---|---|
| `people` | name, headline, organisation | blank and mark erased; keep the row and id |
| `entity_identifiers` | handles, profile URLs | delete |
| `team_memberships`, `judging_assignments` | links to the person | delete |
| `teams`, `projects` | names or descriptions that contain the person's name | reviewer edits |
| `claims`, `claim_evidence.excerpt` | names inside values and quoted passages | scrub |
| `claim_revisions`, `audit_log`, `merge_history` | earlier values, reasons | scrub values, keep who did what and when |
| merged duplicate records | the old copy of the name | same as `people` |
| `sources` | `excerpt`, `content_text`, `title`, URLs containing a name | clear text; withhold the URL |
| `candidates.payload` | extracted names, including rejected ones | delete or scrub |
| `review_tasks.details`, `research_jobs` | ids, queries, errors, summaries | scrub; delete old jobs |
| Redis | queued job payloads and results | expire; flush on request |
| database backups | everything | fixed retention; re-run the erasure log after any restore |
| exports, `data/pilot/people.json`, shared copies | everything exported | regenerate; ask holders to delete |
| Git | anything ever committed | why personal data is never committed |
| Tavily, Firecrawl, Anthropic, GitHub | requests and cached pages | check each provider's retention terms and settings (not yet checked) |

## Erasure workflow

1. **Intake.** Record the request id, date and scope. Verify the requester controls an identifier
   already linked to the person, without collecting new documents where possible.
2. **Freeze.** Hide the person from API responses at once, before the scrub finishes.
3. **Find.** Start from the person id and every id merged into it, then search text columns for the
   name and handles. Matches by name alone go to a reviewer, because namesakes exist.
4. **Scrub** in one transaction, following the table above.
5. **Suppress.** Store a keyed hash of each identifier, and of name plus edition, so later
   discovery drops or queues the person instead of re-creating them. Keep the key outside the
   database. A hash is still personal data; say so in the privacy notice.
6. **Verify.** A search for the name and handles across the database returns nothing.
7. **Report** to the requester what was removed, what was kept and why.

Team results stay: "Team X placed second" remains true with a member unnamed. The team's record
says that a member was removed, so the gap isn't mistaken for missing research.

## Retention, proposed

| Data | Keep |
|---|---|
| retrieved page text (`content_text`) | 90 days after review, then drop; keep URL, hash and quote |
| rejected candidates | 30 days, then keep only the dedupe hash |
| research job payloads and errors | 90 days |
| backups | 35 days |
| approved records | while accurate and relevant; review yearly |

## Rules that apply now

- No phone numbers, private emails, home addresses or sensitive attributes.
- No names of people who appear to be children.
- Nothing personal in Git while the repository is public.

## To build, in order

1. `erase_person` service with the verification search, and tests covering every table above.
2. Suppression list checked in `store_candidates` and record creation.
3. Retention job.
