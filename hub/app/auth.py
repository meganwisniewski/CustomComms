"""Passkey (WebAuthn) authentication for the hub.

Auth is OFF unless ``settings.auth_rp_id`` is set, so the app stays reachable
on the tailnet until it is deliberately switched on. Sessions and ceremony
challenges are carried in HMAC-signed cookies, so no server-side session store
is needed. Registered credentials live in the ``settings`` table.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from . import db
from .config import settings

SESSION_COOKIE = "cc_session"
CHALLENGE_COOKIE = "cc_challenge"
SESSION_TTL = 30 * 24 * 3600  # 30 days
CHALLENGE_TTL = 300  # 5 minutes
_CREDS_KEY = "webauthn_creds"


# --------------------------------------------------------------------------- #
# Enablement + configuration
# --------------------------------------------------------------------------- #
def enabled() -> bool:
    """Auth gate is active only once a relying-party id is configured."""
    return bool((settings.auth_rp_id or "").strip())


def rp_id() -> str:
    return (settings.auth_rp_id or "").strip()


def origin() -> str:
    o = (settings.auth_origin or "").strip()
    return o or (f"https://{rp_id()}" if rp_id() else "")


# --------------------------------------------------------------------------- #
# Signing (sessions + challenges share one secret)
# --------------------------------------------------------------------------- #
def _secret() -> bytes:
    """Signing key for sessions/challenges: a random secret kept in the DB and
    used for nothing else (deliberately NOT the hub API token, which webhook
    senders put in URLs and the client bundle carries)."""
    base = db.get_setting("auth_secret", "")
    if not base:
        base = secrets.token_hex(32)
        db.set_setting("auth_secret", base)
    return hashlib.sha256(b"customcomms-auth:" + base.encode()).digest()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sign(payload: dict, typ: str) -> str:
    """Sign ``payload`` for one purpose. ``typ`` is covered by the signature so a
    challenge cookie (handed to anonymous visitors) can't be replayed as a session."""
    body = _b64(json.dumps({**payload, "typ": typ}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def _unsign(token: str | None, typ: str) -> dict | None:
    if not token or "." not in token:
        return None
    body, sig = token.rsplit(".", 1)
    expected = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(_unb64(body))
    except (ValueError, TypeError):
        return None
    if data.get("typ") != typ:
        return None
    if float(data.get("exp", 0)) < time.time():
        return None
    return data


# --------------------------------------------------------------------------- #
# Sessions
# --------------------------------------------------------------------------- #
def new_session() -> str:
    return _sign({"sub": "owner", "exp": time.time() + SESSION_TTL}, "session")


def session_valid(cookie: str | None) -> bool:
    return _unsign(cookie, "session") is not None


def is_authed(cookie: str | None) -> bool:
    """A request is authorized when auth is off, or the session cookie checks out."""
    if not enabled():
        return True
    return session_valid(cookie)


# --------------------------------------------------------------------------- #
# Challenge cookie (stateless: the signed challenge rides in a short-lived cookie)
# --------------------------------------------------------------------------- #
def seal_challenge(challenge_b64: str) -> str:
    return _sign({"c": challenge_b64, "exp": time.time() + CHALLENGE_TTL}, "challenge")


def open_challenge(cookie: str | None) -> str | None:
    data = _unsign(cookie, "challenge")
    return data.get("c") if data else None


# --------------------------------------------------------------------------- #
# Credential storage
# --------------------------------------------------------------------------- #
def _creds() -> list[dict]:
    return db.get_setting(_CREDS_KEY, []) or []


def _save_creds(creds: list[dict]) -> None:
    db.set_setting(_CREDS_KEY, creds)


def has_credentials() -> bool:
    return len(_creds()) > 0


def list_credentials() -> list[dict]:
    """Safe-to-expose view (no secrets): label + created time only."""
    return [
        {"label": c.get("label", "passkey"), "created_at": c.get("created_at", 0)}
        for c in _creds()
    ]


# --------------------------------------------------------------------------- #
# Registration ceremony
# --------------------------------------------------------------------------- #
def registration_options() -> tuple[str, str]:
    """Return (options_json, challenge_b64)."""
    opts = generate_registration_options(
        rp_id=rp_id(),
        rp_name="CustomComms",
        user_name="owner",
        user_display_name="Owner",
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=_unb64(c["id"])) for c in _creds()
        ],
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
    )
    return options_to_json(opts), _b64(opts.challenge)


def verify_registration(credential: dict, challenge_b64: str, label: str = "passkey") -> None:
    res = verify_registration_response(
        credential=credential,
        expected_challenge=_unb64(challenge_b64),
        expected_rp_id=rp_id(),
        expected_origin=origin(),
        require_user_verification=False,
    )
    creds = _creds()
    creds.append(
        {
            "id": _b64(res.credential_id),
            "public_key": _b64(res.credential_public_key),
            "sign_count": res.sign_count,
            "label": label or "passkey",
            "created_at": int(time.time()),
        }
    )
    _save_creds(creds)


# --------------------------------------------------------------------------- #
# Authentication ceremony
# --------------------------------------------------------------------------- #
def authentication_options() -> tuple[str, str]:
    opts = generate_authentication_options(
        rp_id=rp_id(),
        allow_credentials=[
            PublicKeyCredentialDescriptor(id=_unb64(c["id"])) for c in _creds()
        ],
        user_verification=UserVerificationRequirement.PREFERRED,
    )
    return options_to_json(opts), _b64(opts.challenge)


def verify_authentication(credential: dict, challenge_b64: str) -> None:
    cred_id = credential.get("id") or credential.get("rawId")
    creds = _creds()
    match = next((c for c in creds if c["id"] == cred_id), None)
    if match is None:
        raise ValueError("unknown credential")
    res = verify_authentication_response(
        credential=credential,
        expected_challenge=_unb64(challenge_b64),
        expected_rp_id=rp_id(),
        expected_origin=origin(),
        credential_public_key=_unb64(match["public_key"]),
        credential_current_sign_count=match["sign_count"],
        require_user_verification=False,
    )
    match["sign_count"] = res.new_sign_count
    _save_creds(creds)


# --------------------------------------------------------------------------- #
# Setup-token gate (authorizes registering the first passkey)
# --------------------------------------------------------------------------- #
def setup_token_ok(token: str | None) -> bool:
    expected = (settings.auth_setup_token or "").strip()
    if not expected:
        return False
    return bool(token) and hmac.compare_digest(token.strip(), expected)


# Re-export for callers that want the browser's base64url helper.
__all__ = [
    "SESSION_COOKIE",
    "CHALLENGE_COOKIE",
    "SESSION_TTL",
    "CHALLENGE_TTL",
    "enabled",
    "rp_id",
    "origin",
    "new_session",
    "session_valid",
    "is_authed",
    "seal_challenge",
    "open_challenge",
    "has_credentials",
    "list_credentials",
    "registration_options",
    "verify_registration",
    "authentication_options",
    "verify_authentication",
    "setup_token_ok",
    "base64url_to_bytes",
]
