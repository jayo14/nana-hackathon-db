# Collected events

Events gathered for the 2023 to 2026 collection, plus every earlier edition of a series that
started before 2023. One file per series in `events/`, in the same format as `data/pilot/events`.

- Every edition, entry, result and prize cites a source key and a short quote from that source.
- People's names (judges, founders, team members) are not kept here. They go in `people.json`
  beside this file, which Git ignores, and the loader merges it in when it is present.
- `unknown` lists what the sources don't say yet. `conflicts` keeps sources that disagree.

Load as unpublished candidates, then review and publish:

    python -m app.pilot.loader data/collection
    python -m app.pilot.publish --reviewer NAME --apply

`hackathon.event_type: "ideathon"` marks a contest whose sources describe pitches or presented
solutions and no build round. These are kept on the owner's call; filter on the tag to leave them
out of build-hackathon comparisons. The loader ignores the field.
- Ecobank InnovateX and Heirs Insurance Hackathon are pitch or proposal contests, tagged `event_type: "ideathon"` on the owner's call (27 Dec 2026).
