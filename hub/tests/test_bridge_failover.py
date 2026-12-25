"""BlueBubbles failover between the Tailscale (primary) and home-network address.

Runs standalone:  python tests/test_bridge_failover.py
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile

os.environ.setdefault("HUB_DATABASE_PATH", os.path.join(tempfile.mkdtemp(), "bf.db"))
os.environ.setdefault("CHANNELS_ENABLED", "imessage")
os.environ.setdefault("BLUEBUBBLES_URL", "http://100.70.0.1:1234")
os.environ.setdefault("BLUEBUBBLES_FALLBACK_URL", "http://192.168.1.50:1234/")
os.environ.setdefault("BLUEBUBBLES_PASSWORD", "pw")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402

from app.channels import imessage as im  # noqa: E402

_Real = httpx.AsyncClient
UP: set[str] = set()


def _handler(req: httpx.Request) -> httpx.Response:
    host = req.url.host
    if host not in UP:
        raise httpx.ConnectTimeout("down", request=req)
    return httpx.Response(200, json={"status": 200, "data": "pong"})


def _run(coro):
    im.httpx.AsyncClient = lambda **kw: _Real(transport=httpx.MockTransport(_handler), **kw)
    try:
        return asyncio.run(coro)
    finally:
        im.httpx.AsyncClient = _Real


def test_failover_and_back():
    ch = im.IMessageChannel()
    assert ch.base_url == "http://100.70.0.1:1234"
    UP.clear(); UP.add("100.70.0.1")
    assert _run(ch.health()) == "ok" and ch.base_url == "http://100.70.0.1:1234"
    # Tailscale on the Mac drops; BlueBubbles still up on the home network.
    UP.clear(); UP.add("192.168.1.50")
    assert _run(ch.health()) == "ok"
    assert ch.base_url == "http://192.168.1.50:1234"
    # Tailscale returns: switch back to the encrypted path.
    UP.add("100.70.0.1")
    assert _run(ch.health()) == "ok" and ch.base_url == "http://100.70.0.1:1234"
    # Both down: report unreachable, keep the current address.
    UP.clear()
    assert _run(ch.health()).startswith("unreachable")
    assert ch.base_url == "http://100.70.0.1:1234"


def test_no_fallback_configured():
    ch = im.IMessageChannel()
    ch.fallback_url = ""
    UP.clear()
    assert _run(ch.health()).startswith("unreachable")
    assert ch.base_url == ch.primary_url


def test_attachment_preview_width_passed_to_bluebubbles():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["width"] = req.url.params.get("width")
        seen["path"] = req.url.raw_path.decode().split("?")[0]
        return httpx.Response(200, content=b"img", headers={"content-type": "image/jpeg"})

    ch = im.IMessageChannel()
    im.httpx.AsyncClient = lambda **kw: _Real(transport=httpx.MockTransport(handler), **kw)
    try:
        body, ctype = asyncio.run(ch.download_attachment("at/1", width=720))
        assert body == b"img" and ctype == "image/jpeg"
        assert seen["width"] == "720" and seen["path"].endswith("/attachment/at%2F1/download")
        asyncio.run(ch.download_attachment("at/1"))
        assert seen["width"] is None
    finally:
        im.httpx.AsyncClient = _Real


if __name__ == "__main__":
    failures = 0
    for _name in sorted(n for n in dict(globals()) if n.startswith("test_")):
        try:
            globals()[_name]()
            print("ok:", _name)
        except AssertionError as exc:
            failures += 1
            print("FAIL:", _name, "->", exc)
    print("ALL BRIDGE FAILOVER TESTS PASSED" if not failures else f"{failures} FAILURE(S)")
    sys.exit(1 if failures else 0)
