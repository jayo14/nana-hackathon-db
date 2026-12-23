"""URL normalisation and platform classification."""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING = {"fbclid", "gclid", "igshid", "igsh", "ref", "ref_src", "trk", "rcm", "si", "s", "t"}
_TWO_LEVEL = {"com.ng", "edu.ng", "gov.ng", "org.ng", "net.ng", "co.uk", "ac.uk", "org.uk"}
_PLATFORMS = {
    "linkedin.com": "linkedin",
    "x.com": "x",
    "twitter.com": "x",
    "instagram.com": "instagram",
    "facebook.com": "facebook",
    "github.com": "github",
    "youtube.com": "youtube",
    "youtu.be": "youtube",
}
# Their terms restrict automated collection: keep links and search metadata only.
RESTRICTED_PLATFORMS = {"linkedin", "x", "instagram", "facebook"}


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"Not a web URL: {url!r}")
    host = parts.hostname.removeprefix("www.").removeprefix("m.")
    if host == "twitter.com":
        host = "x.com"
    if parts.port and parts.port not in (80, 443):
        host = f"{host}:{parts.port}"
    query = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        # "s" and "t" are share trackers on social hosts but meaningful elsewhere.
        if not k.startswith("utm_")
        and (k not in _TRACKING or (k in {"s", "t"} and host not in _PLATFORMS))
    )
    return urlunsplit(("https", host, parts.path.rstrip("/"), urlencode(query), ""))


def publisher_domain(url: str) -> str:
    labels = (urlsplit(url).hostname or "").removeprefix("www.").split(".")
    size = 3 if ".".join(labels[-2:]) in _TWO_LEVEL else 2
    domain = ".".join(labels[-size:])
    return "x.com" if domain == "twitter.com" else domain


def platform_of(url: str) -> str:
    return _PLATFORMS.get(publisher_domain(url), "web")


def is_restricted(url: str) -> bool:
    return platform_of(url) in RESTRICTED_PLATFORMS
