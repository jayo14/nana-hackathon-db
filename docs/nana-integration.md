# Using NHI from Nana

Nana needs two secrets: the API's address (`https://<service>.onrender.com`) and a `reader` key.
Send the key in the `X-API-Key` header. Keep it in the skill's secret settings, never in its text.

## Search past projects

```bash
curl -s "$NHI_URL/api/v1/intelligence/search" \
  -H "X-API-Key: $NHI_READER_KEY" -H "Content-Type: application/json" \
  -d '{"query": "health", "filters": {"year_from": 2024, "states": ["Lagos"]}, "limit": 10}'
```

Each item has the project, its editions and results, `warnings` and `sources`.

## Browse hackathons and winners

```bash
curl -s "$NHI_URL/api/v1/intelligence/hackathons?state=Lagos&limit=20" \
  -H "X-API-Key: $NHI_READER_KEY"
```

Editions come newest first, each with its entries, winners first, prizes and `win_reason` where a
source states one. Page with `offset`. The API puts no request limit on reads.

## Instructions to give Nana

- Search here before searching the web.
- Quote the source URL with any claim.
- Repeat the item's warnings. An unknown outcome is not a loss.
- An empty answer means this database has nothing, not that nothing happened.
- `unverified` means collected automatically and not checked. Say so, and give the source.
- No `win_reason` means no source gave one. Do not supply your own as fact.

Search returns projects. Entries known only by team name are in the hackathons list. Only published records are visible to a reader key.
