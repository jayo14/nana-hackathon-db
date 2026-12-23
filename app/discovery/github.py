import httpx

from app.discovery.base import DiscoveredItem, request_json
from app.models.enums import SourceAuthority


class GitHubAdapter:
    """Repository search. A hit is a lead, not proof the project entered anything."""

    name = "github"

    def __init__(self, token: str = "", client: httpx.Client | None = None):
        self._headers = {"Accept": "application/vnd.github+json", "User-Agent": "nhi-research"}
        if token:
            self._headers["Authorization"] = f"Bearer {token}"
        self._client = client or httpx.Client(timeout=30)

    def search(self, query: str, limit: int = 20) -> list[DiscoveredItem]:
        if " in:" not in query:
            query = f"{query} in:name,description,readme"
        data = request_json(
            self._client,
            "GET",
            "https://api.github.com/search/repositories",
            headers=self._headers,
            params={"q": query, "per_page": min(limit, 100)},
        )
        return [
            DiscoveredItem(
                url=r["html_url"],
                title=r["full_name"],
                snippet=r.get("description"),
                authority=SourceAuthority.REPOSITORY,
            )
            for r in data.get("items", [])
        ]
