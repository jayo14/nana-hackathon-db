"""The interface every provider implements, so one can be swapped without touching the rest."""

from dataclasses import dataclass
from datetime import date
from typing import Protocol

import httpx

from app.models.enums import SourceAuthority


class ProviderError(Exception):
    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class DiscoveredItem:
    url: str
    title: str | None
    snippet: str | None
    authority: SourceAuthority = SourceAuthority.SEARCH_RESULT
    published_at: date | None = None


@dataclass(frozen=True)
class Page:
    url: str
    title: str | None
    text: str


class SearchAdapter(Protocol):
    name: str

    def search(self, query: str, limit: int) -> list[DiscoveredItem]: ...


class CrawlAdapter(Protocol):
    name: str

    def fetch(self, url: str) -> Page: ...


def request_json(client: httpx.Client, method: str, url: str, **kw) -> dict:
    try:
        response = client.request(method, url, **kw)
    except httpx.TransportError as exc:
        raise ProviderError(f"{url}: {exc}", retryable=True) from exc
    if response.is_error:
        code = response.status_code
        limited = code == 429 or "retry-after" in response.headers
        raise ProviderError(f"{url}: HTTP {code}", retryable=limited or code >= 500)
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError(f"{url}: response was not JSON", retryable=True) from exc
