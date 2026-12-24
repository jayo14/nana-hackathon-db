"""Posts from X through its official API. Pages on x.com are never scraped.

Uses full-archive search, which needs a pay-per-use or Enterprise developer account and bills
each post returned, so every run has a hard cap on posts read.
"""

import time
from dataclasses import dataclass
from datetime import date, datetime

import httpx

from app.discovery.base import ProviderError, request_json

URL = "https://api.x.com/2/tweets/search/all"
PAGE_MIN, PAGE_MAX = 10, 500


@dataclass(frozen=True)
class Post:
    id: str
    text: str
    posted: date

    @property
    def url(self) -> str:
        return f"https://x.com/i/status/{self.id}"


class XAdapter:
    name = "x"

    def __init__(self, token: str, client: httpx.Client | None = None, pause: float = 1.1):
        if not token:
            raise ProviderError("NHI_X_BEARER_TOKEN is not set")
        self._token = token
        self._client = client or httpx.Client(timeout=30)
        self._pause = pause  # the archive allows one request a second

    def page(self, params: dict) -> tuple[list[Post], dict]:
        time.sleep(self._pause)
        data = request_json(
            self._client,
            "GET",
            URL,
            headers={"Authorization": f"Bearer {self._token}"},
            params={"tweet.fields": "created_at", **params},
        )
        posts = [
            Post(p["id"], p["text"], datetime.fromisoformat(p["created_at"]).date())
            for p in data.get("data", [])
        ]
        return posts, data.get("meta", {})


def _read(adapter: XAdapter, window: dict, budget: int) -> tuple:
    """Read one time window until it ends or the budget does: posts, resume token, newest id."""
    posts, token, newest, empty = [], window.get("token"), None, 0
    while budget - len(posts) >= PAGE_MIN and empty < 2:
        params = {**window["params"], "max_results": min(PAGE_MAX, budget - len(posts))}
        if token:
            params["next_token"] = token
        try:
            page, meta = adapter.page(params)
        except ProviderError:
            if not posts:
                raise
            break  # keep what was read and resume from here next time
        empty = 0 if page else empty + 1
        posts += page
        newest = newest or meta.get("newest_id")
        token = meta.get("next_token")
        if not token:
            break
    return posts, token, newest


def collect(
    adapter: XAdapter, query: str, cursor: dict, budget: int, since: date
) -> tuple[list[Post], dict]:
    """New posts first, then as much older history as the budget still covers.

    `cursor` is what the previous call returned: the newest post seen and the windows left
    unfinished.
    """
    newest, pending = cursor.get("newest"), list(cursor.get("pending", []))
    params = {"query": query}
    params |= {"since_id": newest} if newest else {"start_time": f"{since.isoformat()}T00:00:00Z"}
    posts, token, seen = _read(adapter, {"params": params}, budget)
    if token:
        pending.append({"params": params, "token": token})
    newest = seen or newest
    while pending and budget - len(posts) >= PAGE_MIN:
        window = pending.pop(0)
        more, token, _ = _read(adapter, window, budget - len(posts))
        posts += more
        if token:
            pending.insert(0, {**window, "token": token})
            break
    return posts, {"newest": newest, "pending": pending}
