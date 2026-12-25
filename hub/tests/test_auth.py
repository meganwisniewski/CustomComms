"""Auth tests: session + challenge signing, the enable gate, credential storage.

The full WebAuthn ceremony needs a real authenticator, so these cover the parts
we own: HMAC-signed cookies, tamper/expiry rejection, and the on/off gate.
Runs standalone:  python tests/test_auth.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import time

os.environ.setdefault("HUB_DATABASE_PATH", os.path.join(tempfile.mkdtemp(), "auth.db"))
os.environ.setdefault("HUB_API_TOKEN", "secret-for-signing")
os.environ.setdefault("AUTH_RP_ID", "hub.example.ts.net")
os.environ.setdefault("AUTH_SETUP_TOKEN", "let-me-in")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import auth, db  # noqa: E402

db.init(os.environ["HUB_DATABASE_PATH"])


def test_enabled_and_origin():
    assert auth.enabled() is True
    assert auth.rp_id() == "hub.example.ts.net"
    # origin defaults to https://<rp_id> when not set explicitly
    assert auth.origin() == "https://hub.example.ts.net"


def test_session_roundtrip():
    tok = auth.new_session()
    assert auth.session_valid(tok)
    assert auth.is_authed(tok)
    assert not auth.session_valid(None)
    assert not auth.is_authed(None)


def test_session_tamper_rejected():
    tok = auth.new_session()
    body, sig = tok.rsplit(".", 1)
    forged = body + "." + ("A" * len(sig))
    assert not auth.session_valid(forged)
    assert not auth.session_valid(body + ".")
    assert not auth.session_valid("garbage")


def test_session_expiry():
    expired = auth._sign({"sub": "owner", "exp": time.time() - 1}, "session")
    assert auth._unsign(expired, "session") is None


def test_challenge_roundtrip():
    sealed = auth.seal_challenge("abc123")
    assert auth.open_challenge(sealed) == "abc123"
    assert auth.open_challenge(None) is None
    assert auth.open_challenge("nope") is None


def test_cookie_types_not_interchangeable():
    # Challenge cookies go to anonymous visitors, so must never act as sessions.
    assert not auth.session_valid(auth.seal_challenge("abc123"))
    assert auth.open_challenge(auth.new_session()) is None


def test_setup_token():
    assert auth.setup_token_ok("let-me-in")
    assert not auth.setup_token_ok("wrong")
    assert not auth.setup_token_ok(None)
    assert not auth.setup_token_ok("")


def test_credential_storage():
    db.set_setting("webauthn_creds", [])
    assert auth.has_credentials() is False
    db.set_setting(
        "webauthn_creds",
        [{"id": "AAAA", "public_key": "BBBB", "sign_count": 0, "label": "iPhone", "created_at": 1}],
    )
    assert auth.has_credentials() is True
    view = auth.list_credentials()
    assert view == [{"label": "iPhone", "created_at": 1}]
    # the safe view must not leak key material
    assert "public_key" not in view[0] and "id" not in view[0]


def test_disabled_gate_is_open(monkeypatch=None):
    # When auth is off, is_authed is True regardless of cookie.
    from app.config import settings
    original = settings.auth_rp_id
    settings.auth_rp_id = ""
    try:
        assert auth.enabled() is False
        assert auth.is_authed(None) is True
        assert auth.is_authed("anything") is True
    finally:
        settings.auth_rp_id = original


def test_middleware_gate():
    """With auth enabled, protected routes are gated; open ones are reachable."""
    os.environ.setdefault("CHANNELS_ENABLED", "imessage")
    os.environ.setdefault("BLUEBUBBLES_URL", "http://fake.local:1234")
    from fastapi.testclient import TestClient
    from app import main

    client = TestClient(main.app, follow_redirects=False)

    # Open endpoints
    assert client.get("/health").status_code == 200
    assert client.get("/login").status_code == 200
    status = client.get("/auth/status").json()
    assert status["enabled"] is True

    # API call without a session -> 401
    assert client.get("/conversations").status_code == 401

    # HTML navigation without a session -> redirect to /login
    r = client.get("/", headers={"accept": "text/html"})
    assert r.status_code == 302 and r.headers["location"] == "/login"

    # A valid session cookie opens the gate.
    client.cookies.set(auth.SESSION_COOKIE, auth.new_session())
    # /conversations will 503 (no real bridge) but must get PAST the auth gate.
    assert client.get("/conversations").status_code != 401


def test_login_challenge_cannot_open_gate():
    """Regression: replaying the public login challenge as a session was a full bypass."""
    from fastapi.testclient import TestClient
    from app import main

    db.set_setting("webauthn_creds", [{"id": "AAAA", "public_key": "AAAA", "sign_count": 0}])
    try:
        anon = TestClient(main.app, base_url="https://hub.example.ts.net")
        r = anon.post("/auth/login/options")
        assert r.status_code == 200
        replay = {"cookie": f"{auth.SESSION_COOKIE}={r.cookies[auth.CHALLENGE_COOKIE]}"}
        attacker = TestClient(main.app, base_url="https://hub.example.ts.net")
        assert attacker.get("/notify/prefs", headers=replay).status_code == 401
        assert attacker.post("/auth/register/options", headers=replay).status_code == 401
        good = {"cookie": f"{auth.SESSION_COOKIE}={auth.new_session()}"}
        assert attacker.get("/notify/prefs", headers=good).status_code == 200
    finally:
        db.set_setting("webauthn_creds", [])


def test_webhooks_bypass_session_gate_but_need_token():
    """BlueBubbles can't hold a session: /webhooks/* skips the passkey gate but
    still requires the hub token."""
    from fastapi.testclient import TestClient
    from app import main

    c = TestClient(main.app, base_url="https://hub.example.ts.net")
    payload = {"type": "typing-indicator", "data": {}}  # ignored by the channel
    url = f"/webhooks/{main.registry.names()[0]}"  # any enabled channel
    assert c.post(url, json=payload).status_code == 401
    assert c.post(url + "?token=wrong", json=payload).status_code == 401
    ok = c.post(url + "?token=secret-for-signing", json=payload)
    assert ok.status_code == 200, ok.text
    hdr = c.post(url, json=payload, headers={"X-Hub-Token": "secret-for-signing"})
    assert hdr.status_code == 200
    # The rest of the app stays gated.
    assert c.get("/conversations").status_code == 401


def test_session_secret_independent_of_hub_token():
    """Knowing HUB_API_TOKEN (it appears in webhook URLs) must not let anyone mint sessions."""
    import base64, hashlib, hmac as _hmac, json as _json
    from app.config import settings
    body = base64.urlsafe_b64encode(_json.dumps(
        {"sub": "owner", "exp": time.time() + 60, "typ": "session"}, separators=(",", ":")
    ).encode()).decode().rstrip("=")
    old_key = hashlib.sha256(b"customcomms-auth:" + settings.hub_api_token.encode()).digest()
    sig = base64.urlsafe_b64encode(_hmac.new(old_key, body.encode(), hashlib.sha256).digest()).decode().rstrip("=")
    assert not auth.session_valid(f"{body}.{sig}")
    assert auth.session_valid(auth.new_session())


def test_access_log_redacts_token():
    import logging
    from app import main
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                            ("1.2.3.4:5", "POST", "/webhooks/imessage?token=abc123&x=1", "1.1", 200), None)
    main._RedactTokenFilter().filter(rec)
    assert "abc123" not in rec.getMessage() and "token=<redacted>&x=1" in rec.getMessage()


def test_install_assets_public_but_only_for_reads():
    """Phones fetch the manifest/icons without the session cookie; nothing else opens up."""
    import mimetypes
    from fastapi.testclient import TestClient
    from app import main

    c = TestClient(main.app, base_url="https://hub.example.ts.net")
    for path in ("/manifest.webmanifest", "/apple-touch-icon.png", "/icon-192.png", "/icon.svg"):
        # Past the gate: 200 with a built client, 404 in tests (no client_dist), never 401.
        assert c.get(path).status_code != 401, path
        assert c.post(path).status_code == 401, path
    assert c.get("/icon-999.png").status_code == 401
    assert c.get("/manifest.webmanifest.bak").status_code == 401
    assert mimetypes.guess_type("x.webmanifest")[0] == "application/manifest+json"


def test_cache_headers():
    """App page never cached stale; hashed bundles cached for good."""
    from fastapi.testclient import TestClient
    from app import main

    c = TestClient(main.app, base_url="https://hub.example.ts.net")
    assert c.get("/manifest.webmanifest").headers.get("cache-control") == "no-cache"
    assert c.get("/login").headers.get("cache-control") == "no-cache"
    c.cookies.set(auth.SESSION_COOKIE, auth.new_session())
    assert c.get("/assets/index-abc.js").headers.get("cache-control") == "public, max-age=31536000, immutable"


if __name__ == "__main__":
    failures = 0
    for _name in sorted(n for n in dict(globals()) if n.startswith("test_")):
        try:
            globals()[_name]()
            print("ok:", _name)
        except AssertionError as exc:
            failures += 1
            print("FAIL:", _name, "->", exc)
    print("ALL AUTH TESTS PASSED" if not failures else f"{failures} FAILURE(S)")
    sys.exit(1 if failures else 0)
