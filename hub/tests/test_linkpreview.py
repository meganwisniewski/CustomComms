"""Link previews: the safety checks and the metadata parser (no network).

Runs standalone:  python tests/test_linkpreview.py
"""
from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402

from app import linkpreview as lp  # noqa: E402

PUBLIC = {"example.com": ["93.184.215.14"], "news.example": ["2606:2800:21f:cb07::1"]}
PRIVATE = {"router.home": ["192.168.12.1"], "ha.local": ["192.168.12.229"], "evil.example": ["93.184.215.14", "127.0.0.1"],
           "ts.example": ["100.115.237.105"], "meta.example": ["169.254.169.254"], "v6local.example": ["::1"]}


async def fake_resolve(host):
    if host in PUBLIC:
        return PUBLIC[host]
    if host in PRIVATE:
        return PRIVATE[host]
    raise OSError("no such host")


def allowed(url):
    return asyncio.run(lp.url_is_allowed(url, fake_resolve))


def test_blocks_home_network_tailscale_and_odd_urls():
    assert allowed("https://example.com/page")
    assert allowed("http://news.example/")
    for bad in ("http://router.home/", "http://ha.local:8123/", "https://evil.example/", "https://ts.example/",
                "http://meta.example/latest", "http://v6local.example/", "http://127.0.0.1/", "http://[::1]/",
                "http://192.168.12.229/", "http://100.70.238.42:1234/", "http://[::ffff:192.168.1.1]/",
                "ftp://example.com/", "file:///etc/passwd", "javascript:alert(1)", "https://example.com:8443/",
                "https://user:pw@example.com/", "https://unknown.example/", "http:///nohost"):
        assert not allowed(bad), bad


def test_parser_prefers_open_graph_and_trims():
    html = """<html><head><title> Plain  title </title>
      <meta property="og:title" content="OG &amp; Title"><meta name="description" content="Desc">
      <meta property="og:site_name" content="Example News"></head><body>x</body></html>"""
    assert lp.parse_preview(html, "https://example.com/a") == {
        "url": "https://example.com/a", "title": "OG & Title", "description": "Desc", "site": "Example News"}
    p = lp.parse_preview("<title>" + "a" * 400 + "</title>", "https://www.example.com/")
    assert len(p["title"]) == 140 and p["title"].endswith("…") and p["site"] == "example.com"
    assert lp.parse_preview("<p>no title</p>", "https://example.com") is None
    assert lp.parse_preview("<title><script>alert(1)</script></title>", "https://x.com")["title"] == "<script>alert(1)</script>"


def test_redirect_to_home_network_is_not_followed():
    hits = []

    def handler(req: httpx.Request) -> httpx.Response:
        hits.append(req.url.host)
        if req.url.host == "example.com":
            return httpx.Response(302, headers={"location": "http://router.home/admin"})
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<title>Router admin</title>")

    lp._CACHE.clear()
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    out = asyncio.run(lp.fetch_preview("https://example.com/r", client=client, resolve=fake_resolve))
    assert out is None and hits == ["example.com"], (out, hits)


def test_fetches_public_html_only():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/img":
            return httpx.Response(200, headers={"content-type": "image/png"}, content=b"\\x89PNG")
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"},
                              text='<meta property="og:title" content="Hello">')

    lp._CACHE.clear()
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    assert asyncio.run(lp.fetch_preview("https://example.com/p", client=client, resolve=fake_resolve))["title"] == "Hello"
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)
    assert asyncio.run(lp.fetch_preview("https://example.com/img", client=client, resolve=fake_resolve)) is None


if __name__ == "__main__":
    failures = 0
    for _name in sorted(n for n in dict(globals()) if n.startswith("test_")):
        try:
            globals()[_name]()
            print("ok:", _name)
        except AssertionError as exc:
            failures += 1
            print("FAIL:", _name, "->", exc)
    print("ALL LINK PREVIEW TESTS PASSED" if not failures else f"{failures} FAILURE(S)")
    sys.exit(1 if failures else 0)
