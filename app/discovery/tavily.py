import httpx

from app.discovery.base import DiscoveredItem, ProviderError, request_json


class TavilyAdapter:
    name = "tavily"

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        if not api_key:
            raise ProviderError("NHI_TAVILY_API_KEY is not set")
        self._key = api_key
        self._client = client or httpx.Client(timeout=30)

    def search(
        self, query: str, limit: int = 10, domains: list[str] | None = None
    ) -> list[DiscoveredItem]:
        data = request_json(
            self._client,
            "POST",
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {self._key}"},
            json={"query": query, "max_results": limit}
            | ({"include_domains": domains} if domains else {}),
        )
        return [
            DiscoveredItem(url=r["url"], title=r.get("title"), snippet=r.get("content"))
            for r in data.get("results", [])
        ]
