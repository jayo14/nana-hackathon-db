# Deploying to Render

Everything here can be done from a browser. `render.yaml` creates:

| Service | Plan | Price per month |
|---|---|---|
| `nhi-api` (web) | 0.5c-512mb | $7 |
| `nhi-worker` (background jobs and scheduler) | 0.5c-512mb | $7 |
| `nhi-db` (PostgreSQL 16) | 0.1c-256mb | $6 |
| `nhi-queue` (Key Value) | free | $0 |

Prices are from [render.com/pricing](https://render.com/pricing), read on 2026-12-24. Database
storage is billed on top ($0.30 per GB). The free queue does not keep its contents through a
restart; a job lost that way stays `queued` and can be re-run with
`POST /api/v1/research/jobs/{id}/retry`.

## 1. Create the services

1. In the Render dashboard choose **New > Blueprint**, pick this repository and the branch.
2. Fill in the values it asks for:
   - `NHI_API_KEYS`: `nana:reader:KEY1,me:admin:KEY2`. Make each key a different random string of
     30 or more characters from a password manager. Give Nana only the reader key.
   - `NHI_TAVILY_API_KEY`, `NHI_FIRECRAWL_API_KEY`, `ANTHROPIC_API_KEY`: from each provider.
   - `NHI_GITHUB_TOKEN`: a token with read access to public repositories only.

Migrations run before each deploy. The first deploy also loads the reference events in
`data/pilot` as unpublished candidates. The API is healthy when `/health/ready` answers.

## 2. Publish the reference events

Check the files in `data/pilot/events`, because publishing records you as their reviewer. Then, in
the **Shell** tab of `nhi-api`:

```bash
python -m app.pilot.publish --reviewer YOUR_NAME           # preview
python -m app.pilot.publish --reviewer YOUR_NAME --apply
```

## 3. Check the providers before spending

In the **Shell** tab of `nhi-worker`:

```bash
python -m app.smoke
```

Every line should say `ok`.

## 4. Measure, then switch the schedule on

Start one small job from `/docs` with the admin key, `POST /api/v1/research/jobs`:

```json
{"kind": "discover_events", "params": {"max_queries": 2, "follow": true, "max_follow": 3}}
```

Read what it cost on each provider's usage page. When you're happy with it, set
`NHI_SCHEDULE_ENABLED` to `"true"` in `render.yaml` and commit.

The schedule (Africa/Lagos) is weekly: events on Monday, GitHub on Tuesday, a refresh of stale
pages on Thursday. For every few days, set `NHI_DISCOVERY_DAYS` to `"mon,thu"` and likewise for
the others. `NHI_MAX_FOLLOW` (10), `NHI_MAX_REFRESH` (20), `NHI_STALE_AFTER_DAYS` (7) and
`NHI_JOBS_PER_MINUTE` (10) bound each run. Set spending limits with each provider as well.

A page that has not changed is not sent to the model again.

## Zura Hack: Beta Edition

The organiser's results page is loaded by its own command, so participants' names stay out of this
repository. In the `nhi-worker` shell, which has the Firecrawl key:

```bash
python -m app.pilot.zura
```

Then publish as in step 2. It reads every listed project with its rank, pitch, track, team and
links, and refuses to load a partial read. Look-alike names within the list are kept as separate
entries; one resembling a record from elsewhere waits for review (`GET /api/v1/reviews/tasks`).

## Adding your own dataset

Add one JSON file per event to `data/pilot/events`, in the same shape as the files there: every
record names its sources. Events already loaded are skipped. After it deploys, run
`python -m app.pilot.loader` in the `nhi-api` shell and publish as in step 2.

This repository's visibility decides who can read those files. Keep names of private people and
your own notes out of a public repository.

## Not covered yet

- What the scraper finds goes to a review queue (`GET /api/v1/candidates`). It does **not** reach
  readers until a person creates and approves the records.
- There is no erasure workflow for personal data ([design](data-deletion.md)). Build it before
  collecting many people's profiles.
- `robots.txt` is not checked by this code before a page is retrieved.
