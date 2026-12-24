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

## Instructions to give Nana

- Search here before searching the web.
- Quote the source URL with any claim.
- Repeat the item's warnings. An unknown outcome is not a loss.
- An empty answer means this database has nothing, not that nothing happened.

Search returns projects. Entries whose project is unknown are reached through
`GET /api/v1/editions/{id}/results`. Only published records are visible to a reader key.
