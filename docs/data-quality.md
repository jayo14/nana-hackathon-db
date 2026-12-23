# Data quality rules

## Two separate fields

- `review_state` decides visibility: `candidate`, `approved`, `rejected`, `merged`, `unresolved`.
- `verification_status` says how well evidence supports the record.
- A claim also carries `confidence`, a system estimate that never changes the status.

## Statuses a reviewer can set

| Status | Requires |
|---|---|
| `verified` | An official source, or two independent publishers |
| `corroborated` | Two independent publishers |
| `self_reported` | At least one retrieved or cited source |
| `unverified`, `conflicting` | Nothing |

- A search snippet alone supports nothing.
- Two posts on one platform are one publisher, and platform posts are never "independent".
- A repository cannot independently support a placement or prize.
- Overruling contradicting evidence needs a written reason.

## Publication

- Approval needs an assessed status and approved parent records.
- A record with no remaining support is withdrawn, along with what depends on it.
- A record that becomes `conflicting` stays visible and labelled.
- Correcting a placement or prize resets it to unverified until re-assessed.

## Never done automatically

- Merging records on similar names.
- Turning extracted text into canonical records.
- Overwriting a claim without keeping the previous version.

## Reading the numbers

- Win counts are split by evidence grade, using the weaker of the result and the team
  membership. Category awards are counted apart from overall wins.
- Missing data means unknown. `reported_submission_count` shows how many entries are
  still unfound.
- `/api/v1/quality/coverage` reports each field separately.
