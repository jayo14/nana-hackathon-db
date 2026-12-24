"""Posts from teapawt.org, a third-party front end to X, used when X's own API fails.

Only its documented JSON API is called, with a paid Search Pass key. It is not X and reads X
through unofficial means, so it is the fallback and never the first choice.
"""

import time
from datetime import datetime

import httpx

from app.discovery.base import ProviderError, request_json
from app.discovery.x import Post

_GONE = ("not_found", "suspended", "protected")


class TeapawtAdapter:
    name = "teapawt"

    def __init__(
        self,
        key: str,
        base_url: str = "https://teapawt.org",
        client: httpx.Client | None = None,
        pause: float = 1.1,
    ):
        if not key:
            raise ProviderError("NHI_TEAPAWT_API_KEY is not set")
        self._headers = {"Authorization": f"Bearer {key}"}
        self._url = base_url.rstrip("/") + "/api"
        self._client = client or httpx.Client(timeout=50)
        self._pause = pause

    def page(self, params: dict) -> tuple[list[Post], dict]:
        """Takes the same parameters as the X adapter. Pages hold 20 posts at most."""
        time.sleep(self._pause)
        query = params["query"].replace("-is:retweet", "-filter:retweets")
        if since := params.get("since_id"):
            query += f" since_id:{since}"
        request = {"q": query, "f": "latest"}
        if start := params.get("start_time"):
            request["since"] = start[:10]
        if token := params.get("next_token"):
            request["cursor"] = token
        data = request_json(
            self._client, "GET", f"{self._url}/search", headers=self._headers, params=request
        )
        posts = [
            Post(p["id"], p["text"], datetime.fromisoformat(p["created_at"]).date())
            for p in data.get("data", [])
        ]
        meta = {}
        if posts:
            meta["newest_id"] = max((p.id for p in posts), key=int)
        if cursor := data.get("meta", {}).get("cursor"):
            meta["next_token"] = cursor
        return posts, meta

    def is_gone(self, post_id: str) -> bool:
        """True only when the service says the post or its author is no longer visible."""
        time.sleep(self._pause)
        try:
            response = self._client.get(f"{self._url}/tweets/{post_id}", headers=self._headers)
            if response.is_success:
                return False
            code = response.json()["errors"][0]["code"]
        except (httpx.TransportError, ValueError, KeyError, IndexError) as exc:
            raise ProviderError(f"teapawt lookup failed: {exc}", retryable=True) from exc
        if code in _GONE:
            return True
        raise ProviderError(f"teapawt lookup failed: {code}", retryable=response.status_code >= 500)
