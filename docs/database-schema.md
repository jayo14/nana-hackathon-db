# Database schema

The source of truth is `app/models`; `migrations/versions` builds it.

```mermaid
erDiagram
    organizations ||--o{ hackathons : organizes
    hackathons ||--o{ editions : has
    locations ||--o{ editions : hosts
    editions ||--o{ edition_organizations : involves
    editions ||--o{ challenge_tracks : offers
    editions ||--o{ judging_assignments : has
    editions ||--o{ submissions : receives
    projects ||--o{ submissions : entered_as
    projects ||--o{ project_artifacts : has
    teams ||--o{ submissions : submits
    teams ||--o{ team_memberships : has
    people ||--o{ team_memberships : joins
    people ||--o{ judging_assignments : performs
    submissions ||--o{ results : receives
    results ||--o{ prizes : awards
    sources ||--o{ claim_evidence : provides
    claims ||--o{ claim_evidence : backed_by
    claims ||--o{ claim_revisions : history
```

`claims`, `entity_identifiers`, `review_tasks` and `audit_log` point at records by
`(type, id)`, so one mechanism covers every record type.

Operational tables: `candidates`, `research_jobs`, `review_tasks`, `merge_history`, `audit_log`.

## Rules the database itself enforces

- One edition label per hackathon; one entry per project per edition.
- A rank only on overall, category or track placements; a category award must be named.
- A prize amount needs a currency.
- Foreign keys restrict deletion. The API has no delete endpoints.

## Entries without a known project

`submissions.project_id` is optional so a named team can hold a result before anyone knows what it built.
A submission needs a project or a team, and a team has at most one project-less entry per edition.
No placeholder project is ever invented.
