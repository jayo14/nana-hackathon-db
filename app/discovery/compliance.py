"""X's batch compliance jobs: which stored posts must no longer be kept."""

import json

import httpx

from app.discovery.base import ProviderError, request_json

URL = "https://api.x.com/2/compliance/jobs"
# "rehydrate" means the post was edited, so the stored copy is out of date too.
_DROP = ("delete", "rehydrate")


class ComplianceAdapter:
    def __init__(self, token: str, client: httpx.Client | None = None):
        if not token:
            raise ProviderError("NHI_X_BEARER_TOKEN is not set")
        self._auth = {"Authorization": f"Bearer {token}"}
        self._client = client or httpx.Client(timeout=60)

    def _send(self, method: str, url: str, **kw) -> httpx.Response:
        try:
            response = self._client.request(method, url, **kw)
        except httpx.TransportError as exc:
            raise ProviderError(f"Compliance transfer failed: {exc}", retryable=True) from exc
        if response.is_error:
            raise ProviderError(f"Compliance transfer: HTTP {response.status_code}")
        return response

    def start(self, post_ids: list[str]) -> str:
        data = request_json(self._client, "POST", URL, headers=self._auth, json={"type": "tweets"})[
            "data"
        ]
        # The upload and download addresses are pre-signed: the token is not sent to them.
        self._send(
            "PUT",
            data["upload_url"],
            content="\n".join(post_ids).encode(),
            headers={"Content-Type": "text/plain"},
        )
        return data["id"]

    def gone(self, job_id: str) -> list[str] | None:
        """Post IDs to remove, or None while X is still working."""
        data = request_json(self._client, "GET", f"{URL}/{job_id}", headers=self._auth)["data"]
        if data["status"] in ("created", "in_progress"):
            return None
        if data["status"] != "complete":
            raise ProviderError(f"X compliance job ended as {data['status']}")
        lines = self._send("GET", data["download_url"]).text.splitlines()
        events = [json.loads(line) for line in lines if line.strip()]
        return [e["id"] for e in events if e.get("action") in _DROP]
