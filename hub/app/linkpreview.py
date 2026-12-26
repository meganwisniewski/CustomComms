"""Link previews: fetch a public web page's title/description for a message link.

Fetching URLs that arrive in messages is a server-side request on the user's
home network, so it is locked down:
  * only http/https on the default ports;
  * every hop's host must resolve only to public internet addresses (no
    loopback, private/home-network, link-local/cloud-metadata, Tailscale
    100.64.0.0/10 or fd7a:115c:a1e0::/48, multicast or reserved ranges);
  * redirects are followed by hand (max 3), each re-checked;
  * 5 s timeout, HTML only, at most 256 KB read, no cookies, no images fetched;
  * only <title> and a few <meta> tags are read, and trimmed.
Residual risk: a host could re-resolve between the check and the connection
(DNS rebinding); the short timeout and HTML-only parsing limit what it gains.
Results (including misses) are cached in memory.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

MAX_BYTES = 256 * 1024
TIMEOUT = 5.0
MAX_REDIRECTS = 3
_CACHE: dict[str, tuple[float, dict | None]] = {}
_CACHE_MAX = 500
_HIT_TTL = 24 * 3600
_MISS_TTL = 10 * 60

_BLOCKED_NETS = [
    ipaddress.ip_network("100.64.0.0/10"),       # carrier-grade NAT / Tailscale
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),  # Tailscale IPv6
]


def _ip_is_public(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    if (a.is_private or a.is_loopback or a.is_link_local or a.is_multicast
            or a.is_reserved or a.is_unspecified):
        return False
    return not any(a in n for n in _BLOCKED_NETS)


async def _resolve(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return [i[4][0] for i in infos]


async def url_is_allowed(url: str, resolve=None) -> bool:
    """True if `url` is http(s) on a default port and its host resolves only to
    public addresses."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    if parts.username or parts.password:
        return False
    try:
        port = parts.port
    except ValueError:
        return False
    if port not in (None, 80, 443):
        return False
    host = parts.hostname
    try:
        ips = [str(ipaddress.ip_address(host))]   # literal IP in the URL
    except ValueError:
        try:
            ips = await (resolve or _resolve)(host)
        except (OSError, UnicodeError):
            return False
    return bool(ips) and all(_ip_is_public(i) for i in ips)


class _MetaParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key in ("og:title", "og:description", "og:site_name", "description", "twitter:title"):
                self.meta.setdefault(key, a.get("content", ""))

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title and len(self.title) < 500:
            self.title += data


def _clean(s: str, n: int) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def parse_preview(html: str, url: str) -> dict | None:
    p = _MetaParser()
    try:
        p.feed(html)
    except Exception:  # noqa: BLE001 — malformed HTML: use what was read
        pass
    title = _clean(p.meta.get("og:title") or p.meta.get("twitter:title") or p.title, 140)
    if not title:
        return None
    return {
        "url": url,
        "title": title,
        "description": _clean(p.meta.get("og:description") or p.meta.get("description") or "", 220),
        "site": _clean(p.meta.get("og:site_name") or (urlsplit(url).hostname or "").removeprefix("www."), 60),
    }


async def fetch_preview(url: str, *, client: httpx.AsyncClient | None = None, resolve=None) -> dict | None:
    now = time.time()
    hit = _CACHE.get(url)
    if hit and hit[0] > now:
        return hit[1]
    result = None
    own = client is None
    client = client or httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False,
                                         headers={"User-Agent": "Mozilla/5.0 (link preview)",
                                                  "Accept": "text/html"})
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            if not await url_is_allowed(current, resolve):
                break
            async with client.stream("GET", current) as resp:
                if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                    current = urljoin(current, resp.headers["location"])
                    continue
                if resp.status_code != 200 or "html" not in resp.headers.get("content-type", ""):
                    break
                body = b""
                async for chunk in resp.aiter_bytes():
                    body += chunk
                    if len(body) >= MAX_BYTES:
                        break
                result = parse_preview(body[:MAX_BYTES].decode(resp.encoding or "utf-8", "replace"), current)
                break
    except (httpx.HTTPError, ValueError):
        result = None
    finally:
        if own:
            await client.aclose()
    if len(_CACHE) >= _CACHE_MAX:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[url] = (now + (_HIT_TTL if result else _MISS_TTL), result)
    return result
