"""Posts read from teapawt.org, a third-party front end to X, used when X's own API is not.

The project says its own instances may be scraped, and their robots file allows profiles and
posts. It disallows search, which also sits behind a human check, so search is never requested.
Pages are fetched one at a time with a pause between them.
"""

import time
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import unquote

import httpx

from app.discovery.base import ProviderError
from app.discovery.x import Post

USER_AGENT = "nhi-research/0.3 (hackathon research bot)"
_VOID = {"br", "img", "meta", "link", "input", "source", "path", "circle", "rect", "hr"}


@dataclass
class _Item:
    id: str = ""
    posted: date | None = None
    text: list[str] = field(default_factory=list)
    pinned: bool = False


class _Timeline(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[_Item] = []
        self.cursor: str | None = None
        self.is_timeline = False
        self._stack: list[str] = []  # classes of the open elements

    def _inside(self, name: str) -> bool:
        return any(name in classes.split() for classes in self._stack)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class") or ""
        names = classes.split()
        if "timeline" in names:
            self.is_timeline = True
        if "timeline-item" in names and "show-more" not in names:
            self.items.append(_Item())
        item = self.items[-1] if self.items and self._inside("timeline-item") else None
        href = attrs.get("href") or ""
        if item:
            if "tweet-link" in names and "/status/" in href:
                item.id = href.split("/status/")[1].split("#")[0]
            if "pinned" in names:
                item.pinned = True
            quoted = self._inside("quote")
            title = attrs.get("title") or ""
            if tag == "a" and self._inside("tweet-date") and not quoted and title:
                item.posted = datetime.strptime(title.split(" · ")[0], "%b %d, %Y").date()
            if tag == "br" and self._inside("tweet-content"):
                item.text.append("\n")
        if tag == "a" and self._inside("show-more") and "cursor=" in href:
            self.cursor = unquote(href.split("cursor=")[1].split("&")[0])
        if tag not in _VOID:
            self._stack.append(classes)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if tag not in _VOID and self._stack:
            self._stack.pop()

    def handle_data(self, data):
        if self.items and self._inside("tweet-content") and not self._inside("quote"):
            self.items[-1].text.append(data)


class TeapawtScraper:
    name = "teapawt"

    def __init__(
        self,
        base_url: str = "https://teapawt.org",
        client: httpx.Client | None = None,
        pause: float = 5.0,
    ):
        self._url = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=45)
        self._pause = pause

    def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        time.sleep(self._pause)
        try:
            return self._client.get(
                self._url + path, params=params, headers={"User-Agent": USER_AGENT}
            )
        except httpx.TransportError as exc:
            raise ProviderError(f"teapawt unreachable: {exc}", retryable=True) from exc

    def timeline(self, account: str, cursor: str | None = None) -> tuple[list, str | None]:
        """One page of an account's own posts as (post, pinned) pairs, and the next cursor."""
        if not account.replace("_", "").isalnum() or account.lower() in ("search", "hashtag"):
            raise ProviderError(f"Not an account name: {account}")
        response = self._get(f"/{account}", {"cursor": cursor} if cursor else None)
        if response.status_code != 200:
            raise ProviderError(
                f"teapawt: HTTP {response.status_code} for @{account}",
                retryable=response.status_code in (429, 500, 502, 503),
            )
        page = _Timeline()
        page.feed(response.text)
        if "timeline-protected" in response.text:
            raise ProviderError(f"@{account} is private, so its posts can't be read")
        if not page.is_timeline:
            raise ProviderError(f"teapawt: no timeline on the page for @{account}")
        posts = [
            (Post(i.id, "".join(i.text).strip(), i.posted), i.pinned)
            for i in page.items
            if i.id.isdigit() and i.posted
        ]
        return posts, page.cursor

    def is_gone(self, post_id: str) -> bool:
        """True only when the page says the post or its account no longer exists."""
        response = self._get(f"/i/status/{int(post_id)}")
        if response.status_code == 200:
            return False
        if response.status_code == 404 and any(
            title in response.text for title in ("Tweet not found", "Account not found")
        ):
            return True
        raise ProviderError(
            f"teapawt: HTTP {response.status_code} for post {post_id}",
            retryable=response.status_code in (429, 500, 502, 503),
        )
