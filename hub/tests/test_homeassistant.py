"""Home Assistant notification channel + notification routing (no network).

Runs standalone:  python tests/test_homeassistant.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile

os.environ.setdefault("HUB_DATABASE_PATH", os.path.join(tempfile.mkdtemp(), "ha.db"))
os.environ.setdefault("CHANNELS_ENABLED", "homeassistant,ntfy")
os.environ.setdefault("HA_URL", "http://ha.local:8123/")
os.environ.setdefault("HA_TOKEN", "ha-token")
os.environ.setdefault("HA_NOTIFY_TARGET", "mobile_app_test_phone")
os.environ.setdefault("NTFY_TOPIC", "fallback-topic")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402

from app import db  # noqa: E402
from app.channels import homeassistant as ha_mod  # noqa: E402
from app.channels.homeassistant import HomeAssistantChannel  # noqa: E402

db.init(os.environ["HUB_DATABASE_PATH"])

_RealClient = httpx.AsyncClient


def _with_transport(handler):
    """Make the channel's httpx.AsyncClient use a mock transport."""
    ha_mod.httpx.AsyncClient = lambda **kw: _RealClient(transport=httpx.MockTransport(handler), **kw)


def _restore():
    ha_mod.httpx.AsyncClient = _RealClient


def _send(**kw):
    return asyncio.run(HomeAssistantChannel().send(**kw))


def test_send_calls_notify_service():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json=[])

    _with_transport(handler)
    try:
        r = _send(to="mobile_app_test_phone", body="Alex: hi", title="New message")
    finally:
        _restore()
    assert r.ok, r.error
    assert seen["url"] == "http://ha.local:8123/api/services/notify/mobile_app_test_phone"
    assert seen["auth"] == "Bearer ha-token"
    assert seen["body"] == {"message": "Alex: hi", "title": "New message", "data": {"group": "customcomms"}}


def test_error_classification():
    for code, transient in ((401, False), (400, False), (404, False), (500, True), (503, True)):
        _with_transport(lambda req, c=code: httpx.Response(c, text="nope"))
        try:
            r = _send(to="mobile_app_test_phone", body="x")
        finally:
            _restore()
        assert not r.ok and r.transient is transient, (code, r)

    def boom(req):
        raise httpx.ConnectError("down")

    _with_transport(boom)
    try:
        r = _send(to="mobile_app_test_phone", body="x")
    finally:
        _restore()
    assert not r.ok and r.transient, "unreachable HA should be retried"


def test_rejects_bad_service_name():
    # No request may be made for a target that could alter the URL path.
    _with_transport(lambda req: (_ for _ in ()).throw(AssertionError("request made")))
    try:
        for bad in (None, "", "../states", "notify/evil", "Mobile App"):
            r = _send(to=bad, body="x")
            assert not r.ok and not r.transient, bad
    finally:
        _restore()


def test_notifications_prefer_home_assistant_then_ntfy():
    from app import main
    from app.config import settings

    assert main._notify_target() == ("homeassistant", "mobile_app_test_phone")
    main._notify("Alex: hello", title="New message")
    queued = db.recent(limit=5, status="queued")
    assert queued and queued[0]["channel"] == "homeassistant" and queued[0]["peer"] == "mobile_app_test_phone"

    original = settings.ha_notify_target
    settings.ha_notify_target = ""
    try:
        assert main._notify_target() == ("ntfy", "fallback-topic")
        settings.ntfy_topic, saved_topic = "", settings.ntfy_topic
        try:
            assert main._notify_target() is None
        finally:
            settings.ntfy_topic = saved_topic
    finally:
        settings.ha_notify_target = original


if __name__ == "__main__":
    failures = 0
    for _name in sorted(n for n in dict(globals()) if n.startswith("test_")):
        try:
            globals()[_name]()
            print("ok:", _name)
        except AssertionError as exc:
            failures += 1
            print("FAIL:", _name, "->", exc)
    print("ALL HOME ASSISTANT TESTS PASSED" if not failures else f"{failures} FAILURE(S)")
    sys.exit(1 if failures else 0)
