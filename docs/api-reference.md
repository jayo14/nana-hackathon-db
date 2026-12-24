# API reference

Base path `/api/v1`, header `X-API-Key`. Full request and response schemas are at `/docs`.

## Roles

| Role | Can |
|---|---|
| `reader` | Read approved records. Give Nana this one. |
| `researcher` | Add sources, claims, records and jobs; edit candidates |
| `reviewer` | Set statuses, approve, merge, correct published records |
| `admin` | Everything a reviewer can; reserved for platform administration |

## Records

`organizations`, `locations`, `hackathons`, `editions`, `edition-organizations`,
`challenge-tracks`, `people`, `teams`, `team-memberships`, `judging-assignments`,
`projects`, `project-artifacts`, `submissions`, `results`, `prizes`

Each supports `POST`, `GET` (list, with `limit`, `offset`, `q` and column filters),
`GET /{id}` and `PATCH /{id}` (`changes` and `reason`). A merged ID redirects (308).

Nested: `/hackathons/{id}/editions`, `/editions/{id}/submissions`, `/editions/{id}/judges`,
`/editions/{id}/results`, `/people/{id}/history`.

## Evidence, review and research

| Endpoint | Purpose |
|---|---|
| `POST /sources`, `GET /sources/{id}`, `PATCH /sources/{id}/authority` | Sources |
| `POST /claims`, `GET /claims`, `GET /claims/{id}/history` | Claims |
| `POST /claims/{id}/status`, `POST /claims/{id}/retract` | Verification |
| `POST /reviews/records/{type}/{id}` | `approve`, `reject`, `unresolved`, `request_evidence` |
| `GET /reviews/tasks`, `POST /reviews/tasks/{id}/resolve` | Review queue |
| `POST /identifiers`, `POST /merges`, `POST /merges/{id}/revert` | Identity |
| `GET /candidates`, `POST /candidates/{id}/decision` | Extracted items |
| `POST /research/jobs`, `GET /research/jobs`, `POST /research/jobs/{id}/retry` | Jobs |

Job kinds: `discover_events`, `discover_projects` (needs `event_name`), `search_github`, `search_x`, `search_linkedin`, `remove_deleted`,
`crawl_source`, `extract_source`, `refresh_sources`. `follow: true` chains discovery to crawl and extraction.

## Intelligence

| Endpoint | Purpose |
|---|---|
| `GET /intelligence/hackathons` | Editions with entries, winners, prizes and reasons. Filters: `name`, `state`, `year`, `format`, `limit`, `offset` |
| `POST /intelligence/search` | Keyword search over projects, with citations and gaps |
| `GET /intelligence/recurring-winners?from=&to=&minimum_wins=` | Repeat winners |
| `GET /intelligence/competition-history/{hackathon_id}` | Edition-by-edition record |
| `GET /quality/coverage` | Field-level coverage |

## Adding a record by hand

```bash
api() { curl -s "http://localhost:8000/api/v1$1" -H "X-API-Key: $KEY" \
  -H 'content-type: application/json' "${@:2}"; }

api /sources -d '{"url":"https://example.org/results","authority":"official"}'
api /hackathons -d '{"name":"Example Hackathon","source_ids":["SOURCE_ID"]}'
api "/claims?subject_type=hackathon&subject_id=RECORD_ID"
api /claims/CLAIM_ID/status -d '{"status":"verified"}'
api /reviews/records/hackathon/RECORD_ID \
  -d '{"decision":"approve","reason":"matches the organiser page"}'
```

## Nana search

```bash
api /intelligence/search -d '{"query":"maternal health","filters":{"year_from":2024,
  "states":["Lagos","FCT"]},"include":["teams","people","sources"],"limit":10}'
```
