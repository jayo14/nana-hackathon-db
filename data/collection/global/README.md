# Global collection

Verified global (non-Nigeria-held) hackathon results, kept separate from the Nigerian
records in `data/collection/events/` for mechanism borrowing. Same JSON schema:
`id`, `hackathon`, `sources` (url/authority/title/checked), `organisers`, `editions[]`
with `entries[]` and `results[]`, `conflicts`, `unknown`.

Rules:
- Only results verified against an official/organiser/independent source are added here.
  Self-reported claims stay out until verified; a claim is not a result.
- Prize `state: awarded` means the official prize for the placing; it is not proof of receipt.
  `state: unknown` means the amount is self-reported or unconfirmed; `unknown` says why.
- Placings that fit no database type use `type: unknown`, with the wording in `category`.
- `nigeria_link` is always `international_with_participation`.
- People's names and handles are not kept here. Source links that carry one are marked
  `url_withheld`.
- `format` uses the database values: `physical`, `virtual`, `hybrid` or `unknown`.
- Unknown outcome is not a loss. Winner-only additions are a biased sample.

Added 2027-01-01 from a study of two repeat winners:
10 verified global results. Squad Hackathon 3.0 (Guild, 1st) already exists in the
Nigerian collection and was not duplicated.
