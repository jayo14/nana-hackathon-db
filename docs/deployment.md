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
   - `NHI_X_BEARER_TOKEN`: from [console.x.com](https://console.x.com), with pay-per-use credits.

Migrations run before each deploy. The first deploy also loads the reference events in
`data/pilot` and the collected events in `data/collection` as unpublished candidates, and publishes
the researched winners in `data/research`.
The API is healthy when `/health/ready` answers.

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

## 4. What runs by itself

Collection is on from the first deploy and starts spending as soon as the provider keys are set.
Set a spending limit with each provider first. To hold it back, set `NHI_SCHEDULE_ENABLED` to
`"false"` in `render.yaml`.

| Days (Africa/Lagos) | Job |
|---|---|
| Monday, Thursday | Web search: Lagos first, then each recurring series, then other places |
| Tuesday, Friday | X posts through the official API |
| Wednesday | GitHub repositories |
| Saturday | Re-check pages older than `NHI_STALE_AFTER_DAYS` (7) |

Whatever is extracted is published at once, marked `unverified`, with its source. An entry whose
year or place no source states waits until one does. People are not published. To review before
publishing instead, set `NHI_AUTO_PUBLISH=false`.

### LinkedIn and hashtags

`search_linkedin` runs on the discovery days. It asks Tavily for LinkedIn posts only (needs
`NHI_TAVILY_API_KEY`, up to 20 searches a run) and reads the excerpt Tavily returns. linkedin.com
is never requested, because its terms forbid scraping, so a long post may be cut short.

Hashtags containing "hack" or "zecathon" that appear in stored posts (up to `NHI_MAX_TAGS`, 8) are
searched for on X and LinkedIn, along with one per recurring series. teapawt's hashtag pages are
not read: its robots file disallows them.

### When X's API can't be used

With no X token, or when X refuses every query (no credits, rate limit, outage), the worker reads
organisers' timelines on [teapawt.org](https://teapawt.org), a third-party front end to X. No key
is needed. It reads the accounts in `NHI_WATCH_ACCOUNTS`, plus up to 30 that hackathon posts
mention at least twice, and keeps only posts about hackathons. Each run reads up to
`NHI_TEAPAWT_PAGES_PER_RUN` (80) pages, five seconds apart, and continues further back next time,
as far as `NHI_X_SINCE`.

It does not search: teapawt's robots file disallows that and a human check guards it, so a
hackathon that no watched account posts about is missed. teapawt reads X by unofficial means, so
it can stop without notice, and using it is at your own risk under X's terms. Set
`NHI_TEAPAWT_URL` to nothing to turn it off.

### Posts deleted on X

Every night the worker asks X's batch compliance service which stored posts were deleted, hidden,
suspended or edited. X can take hours, so the answer is collected the following night. The post's
text is erased and anything only it supported is deleted. If X cannot be asked, up to `NHI_REMOVAL_CHECKS_PER_RUN` (100) posts are checked on teapawt, longest unchecked first.

### Cost of the X search

X bills each post returned, USD 0.005 at the time of writing
([X API pricing](https://docs.x.com/x-api/getting-started/pricing)). `NHI_X_MAX_POSTS_PER_RUN`
(200) caps a run at about USD 1. Each post that reports a result is also one model call. Older
posts are read a little further back on each run, down to `NHI_X_SINCE` (2020-01-01). To backfill
faster once, start a bigger job yourself:

```json
{"kind": "search_x", "params": {"max_posts": 2000}}
```

### Adding a recurring hackathon

Names in `app/discovery/series.py` are searched for every year and grouped as one series.
Hackathons the system finds are added to the searches too.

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
