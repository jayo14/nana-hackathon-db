import httpx

from app.discovery.base import Page, ProviderError, request_json
from app.discovery.urls import canonical_url, is_restricted


class FirecrawlAdapter:
    """Retrieves public pages. Never used on platforms that restrict automated collection."""

    name = "firecrawl"

    def __init__(self, api_key: str, client: httpx.Client | None = None):
        if not api_key:
            raise ProviderError("NHI_FIRECRAWL_API_KEY is not set")
        self._key = api_key
        self._client = client or httpx.Client(timeout=90)

    def fetch(self, url: str) -> Page:
        url = canonical_url(url)
        if is_restricted(url):
            raise ProviderError(f"Automated retrieval is not permitted for {url}")
        data = request_json(
            self._client,
            "POST",
            "https://api.firecrawl.dev/v2/scrape",
            headers={"Authorization": f"Bearer {self._key}"},
            json={"url": url, "formats": ["markdown"]},
        )
        body = data.get("data") or {}
        metadata = body.get("metadata") or {}
        status = metadata.get("statusCode", 200)
        if not data.get("success") or status >= 400 or not body.get("markdown"):
            raise ProviderError(f"Could not retrieve {url} (status {status})")
        return Page(url=url, title=metadata.get("title"), text=body["markdown"])
