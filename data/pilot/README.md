# NHI pilot reference set v0.1

Nine Nigerian hackathons, researched by hand on 2026-12-23 without using NHI's pipeline, as the
benchmark to measure that pipeline against. One file per hackathon in `events/`.

- Every entry, result and prize cites a source key and quotes it.
- Quotes were copied from search and scrape output. No program or second person has re-checked
  them against the live pages.
- `conflicts` keeps disagreeing values side by side. `unknown` lists what wasn't found.
- `link_inferred` marks a team joined to a project by deduction, with the reason.
- Nothing here is approved. Loading it creates candidate records for review.
- Judge and team member names are in `people.json`, which Git ignores because this repository
  is public and there is no erasure workflow yet (see `docs/data-deletion.md`). Personal LinkedIn
  post links, which carry names, are in the same file and marked `url_withheld` here. Public
  repository links can still show an owner's handle.

Selection: Lagos 2 (Cavista, with its 2023 Babcock edition added on 2026-12-27, Amala; Zenith Zecathon was the third and now lives in
`data/collection` with every edition from 2019), FCT 2 (Startup Abuja, Abuja Hackathon),
Enugu 1, Rivers 1 (PH Tech Expo), Ogun 1, Kaduna 1, Kano 1.

This is not a complete census of any event. Missing from it does not mean it didn't happen.
