"""Communication Hub — FastAPI application.

One place to send a message. POST to /messages/send and the hub *queues* it;
a background worker delivers it to the named channel with retries, so a message
survives the target being temporarily unreachable (e.g. the iMessage Mac asleep
or rebooting for updates). Reactions queue the same way via /messages/react.
Inbound bridge events land on /webhooks/{channel}.

The client reads conversations/messages/contacts via /conversations, /contacts —
these proxy and clean BlueBubbles' own data (which holds full history).
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import mimetypes
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from . import auth, db, linkpreview, people as people_svc, suggest
from .channels.registry import registry
from .config import settings
from .login_page import LOGIN_HTML
from .convo import clean_contact, clean_conversation, clean_message, contacts_map, resolve_handle
from .delivery import deliver
from .schemas import (
    ChannelInfo,
    EnqueueResponse,
    Handle,
    HealthResponse,
    MessageRecord,
    NewChatRequest,
    NotifyPrefs,
    Person,
    PersonCreate,
    PersonUpdate,
    ReactRequest,
    SendRequest,
    SuggestResponse,
)

log = logging.getLogger("hub")


class _RedactTokenFilter(logging.Filter):
    """Keep ?token=... (webhook auth) out of the access log."""

    _re = re.compile(r"(token=)[^&\s]+")

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                self._re.sub(r"\1<redacted>", a) if isinstance(a, str) else a for a in record.args
            )
        return True


logging.getLogger("uvicorn.access").addFilter(_RedactTokenFilter())


async def worker_loop() -> None:
    """Continuously deliver due queued messages."""
    while True:
        try:
            due = db.claim_due(limit=20)
            for msg in due:
                channel = registry.get(msg["channel"])
                status = await deliver(msg, channel)
                if status != "sent":
                    log.info("msg %s -> %s (%s)", msg["id"], status, msg["channel"])
        except asyncio.CancelledError:
            raise
        except Exception:  # keep the worker alive no matter what
            log.exception("worker loop iteration failed")
        await asyncio.sleep(settings.hub_poll_interval_seconds)


def _notify_prefs() -> NotifyPrefs:
    return NotifyPrefs(**(db.get_setting("notify_prefs") or {}))


def _hm(s: str | None) -> int | None:
    """"HH:MM" -> minutes since midnight, or None."""
    try:
        h, m = (s or "").split(":")
        return int(h) * 60 + int(m)
    except (ValueError, AttributeError):
        return None


def _should_notify(chat_guid: str | None) -> bool:
    """Apply the user's notification preferences: master switch, which people,
    and active hours."""
    p = _notify_prefs()
    if not p.enabled:
        return False
    # Timed per-chat override wins while it's unexpired.
    ov = p.overrides.get(chat_guid) if chat_guid else None
    if ov and ov.until > int(datetime.now(timezone.utc).timestamp() * 1000):
        return ov.action == "notify"
    # People filter.
    if p.people_mode == "selected":
        if not chat_guid or chat_guid not in p.allowed:
            return False
    elif chat_guid and chat_guid in p.muted:
        return False
    # Active-hours filter: when set, only notify inside [active_start, active_end).
    if p.hours_mode == "window":
        start, end = _hm(p.active_start), _hm(p.active_end)
        if start is not None and end is not None and start != end:
            local = datetime.now(timezone.utc) + timedelta(minutes=p.tz_offset_minutes)
            cur = local.hour * 60 + local.minute
            active = (start <= cur < end) if start < end else (cur >= start or cur < end)
            if not active:
                return False
    return True


def _notify_target() -> tuple[str, str] | None:
    """(channel, recipient) for push notifications: Home Assistant if configured,
    else ntfy, else None."""
    ha = settings.ha_notify_target.strip()
    if ha and registry.get("homeassistant") is not None:
        return "homeassistant", ha
    topic = settings.ntfy_topic.strip()
    if topic and registry.get("ntfy") is not None:
        return "ntfy", topic
    return None


def _notify(body: str, title: str | None = None) -> None:
    """Queue a push notification (no-op if no target is configured)."""
    target = _notify_target()
    if target is None:
        return
    channel, peer = target
    try:
        db.enqueue(channel=channel, peer=peer, body=(body[:400] or " "), title=title)
    except Exception:
        log.exception("failed to enqueue %s notification", channel)


async def bridge_monitor_loop() -> None:
    """Watch the iMessage bridge and push an alert when it goes down / recovers."""
    ch = registry.get("imessage")
    if ch is None or not settings.bridge_alerts or _notify_target() is None:
        return
    prev_ok: bool | None = None
    while True:
        try:
            ok = (await ch.health()) == "ok"
            if _notify_prefs().enabled:
                if prev_ok is True and not ok:
                    _notify("⚠️ iMessage bridge is offline — messages will send when it's back.", title="CustomComms")
                elif prev_ok is False and ok:
                    _notify("✅ iMessage bridge is back online.", title="CustomComms")
            prev_ok = ok
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("bridge monitor iteration failed")
        await asyncio.sleep(settings.bridge_check_interval_seconds)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init(settings.hub_database_path)
    tasks = [asyncio.create_task(worker_loop()), asyncio.create_task(bridge_monitor_loop())]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="CustomComms — Communication Hub",
    version="0.4.0",
    summary="Channel-agnostic messaging hub with a store-and-forward delivery queue.",
    lifespan=lifespan,
)

# The client may run cross-origin in dev (Vite on another host/port). Writes are
# still guarded by the X-Hub-Token header; CORS only governs the browser. On the
# private tailnet, allowing any origin is an acceptable trade for simplicity.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def require_token(x_hub_token: str | None = Header(default=None)) -> None:
    """Guard write endpoints with a shared token when one is configured."""
    if settings.hub_api_token and x_hub_token != settings.hub_api_token:
        raise HTTPException(status_code=401, detail="invalid or missing X-Hub-Token")


# --------------------------------------------------------------------------- #
# Passkey (WebAuthn) authentication
# --------------------------------------------------------------------------- #
# Paths reachable without a session. Everything else needs one once auth is on.
_AUTH_OPEN = ("/health", "/login", "/auth")
# App-install assets: phones fetch these without the session cookie (and the
# login page uses them), so they're served to everyone. Public, non-sensitive.
_PUBLIC_ASSETS = frozenset({
    "/manifest.webmanifest", "/icon.svg", "/icon-192.png", "/icon-512.png",
    "/apple-touch-icon.png", "/favicon.svg",
})
_SESSION_COOKIE_KW = dict(httponly=True, secure=True, samesite="lax", path="/")


@app.middleware("http")
async def cache_headers(request: Request, call_next):
    """The app page must never be served stale (iPhone home-screen apps held on
    to old builds); the hashed bundle files under /assets never change, so they
    can be cached for good."""
    resp = await call_next(request)
    path = request.url.path
    if path.startswith("/assets/"):
        resp.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
    elif path in ("/", "/index.html", "/manifest.webmanifest", "/login") or (
        resp.headers.get("content-type", "").startswith("text/html")
    ):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.middleware("http")
async def auth_gate(request: Request, call_next):
    """When auth is enabled, require a valid session for everything except the
    login page, the auth endpoints and /health. Unauthenticated page loads are
    redirected to /login; API calls get a 401."""
    if not auth.enabled():
        return await call_next(request)
    path = request.url.path
    if path == "/health" or path == "/login" or path.startswith("/auth/"):
        return await call_next(request)
    if path in _PUBLIC_ASSETS and request.method in ("GET", "HEAD"):
        return await call_next(request)
    # Webhook senders (BlueBubbles) can't hold a browser session; they're
    # authenticated by the hub token inside inbound_webhook instead.
    if path.startswith("/webhooks/"):
        return await call_next(request)
    if auth.is_authed(request.cookies.get(auth.SESSION_COOKIE)):
        return await call_next(request)
    accepts_html = "text/html" in request.headers.get("accept", "")
    if request.method in ("GET", "HEAD") and accepts_html:
        return RedirectResponse("/login", status_code=302)
    return JSONResponse({"detail": "authentication required"}, status_code=401)


@app.get("/login", include_in_schema=False)
async def login_page() -> HTMLResponse:
    return HTMLResponse(LOGIN_HTML)


@app.get("/auth/status")
async def auth_status(request: Request) -> dict:
    return {
        "enabled": auth.enabled(),
        "authenticated": auth.is_authed(request.cookies.get(auth.SESSION_COOKIE)),
        "has_credentials": auth.has_credentials(),
    }


def _authorize_setup(request: Request, setup_token: str | None) -> None:
    """Registering a passkey requires either an existing session or the setup token."""
    if auth.is_authed(request.cookies.get(auth.SESSION_COOKIE)):
        return
    if auth.setup_token_ok(setup_token):
        return
    raise HTTPException(status_code=401, detail="setup code required")


@app.post("/auth/register/options")
async def auth_register_options(
    request: Request, x_setup_token: str | None = Header(default=None)
) -> Response:
    if not auth.enabled():
        raise HTTPException(status_code=404, detail="auth not enabled")
    _authorize_setup(request, x_setup_token)
    options_json, challenge = auth.registration_options()
    resp = Response(content=options_json, media_type="application/json")
    resp.set_cookie(auth.CHALLENGE_COOKIE, auth.seal_challenge(challenge),
                    max_age=auth.CHALLENGE_TTL, **_SESSION_COOKIE_KW)
    return resp


@app.post("/auth/register/verify")
async def auth_register_verify(
    request: Request, x_setup_token: str | None = Header(default=None)
) -> Response:
    if not auth.enabled():
        raise HTTPException(status_code=404, detail="auth not enabled")
    _authorize_setup(request, x_setup_token)
    challenge = auth.open_challenge(request.cookies.get(auth.CHALLENGE_COOKIE))
    if not challenge:
        raise HTTPException(status_code=400, detail="challenge expired; try again")
    body = await request.json()
    label = str(body.pop("label", "passkey"))[:40]
    try:
        auth.verify_registration(body, challenge, label=label)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"registration failed: {e}")
    resp = JSONResponse({"ok": True})
    resp.set_cookie(auth.SESSION_COOKIE, auth.new_session(),
                    max_age=auth.SESSION_TTL, **_SESSION_COOKIE_KW)
    resp.delete_cookie(auth.CHALLENGE_COOKIE, path="/")
    return resp


@app.post("/auth/login/options")
async def auth_login_options(request: Request) -> Response:
    if not auth.enabled():
        raise HTTPException(status_code=404, detail="auth not enabled")
    if not auth.has_credentials():
        raise HTTPException(status_code=400, detail="no passkeys registered yet")
    options_json, challenge = auth.authentication_options()
    resp = Response(content=options_json, media_type="application/json")
    resp.set_cookie(auth.CHALLENGE_COOKIE, auth.seal_challenge(challenge),
                    max_age=auth.CHALLENGE_TTL, **_SESSION_COOKIE_KW)
    return resp


@app.post("/auth/login/verify")
async def auth_login_verify(request: Request) -> Response:
    if not auth.enabled():
        raise HTTPException(status_code=404, detail="auth not enabled")
    challenge = auth.open_challenge(request.cookies.get(auth.CHALLENGE_COOKIE))
    if not challenge:
        raise HTTPException(status_code=400, detail="challenge expired; try again")
    body = await request.json()
    try:
        auth.verify_authentication(body, challenge)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=401, detail=f"sign-in failed: {e}")
    resp = JSONResponse({"ok": True})
    resp.set_cookie(auth.SESSION_COOKIE, auth.new_session(),
                    max_age=auth.SESSION_TTL, **_SESSION_COOKIE_KW)
    resp.delete_cookie(auth.CHALLENGE_COOKIE, path="/")
    return resp


@app.post("/auth/logout")
async def auth_logout() -> Response:
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth.SESSION_COOKIE, path="/")
    return resp


def _imessage():
    """The iMessage channel, or a 503 if it isn't available for reads."""
    ch = registry.get("imessage")
    if ch is None:
        raise HTTPException(status_code=503, detail="imessage channel not enabled")
    if not ch.configured:
        raise HTTPException(status_code=503, detail="imessage channel not configured")
    return ch


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    channels = {name: await ch.health() for name, ch in registry.all().items()}
    queued = len(db.recent(limit=10_000, status="queued"))
    return HealthResponse(status="ok", channels=channels, queued=queued)


@app.get("/notify/prefs", response_model=NotifyPrefs)
async def get_notify_prefs() -> NotifyPrefs:
    p = _notify_prefs()
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    live = {g: o for g, o in p.overrides.items() if o.until > now_ms}
    if len(live) != len(p.overrides):  # drop expired overrides
        p.overrides = live
        db.set_setting("notify_prefs", p.model_dump())
    return p


@app.put("/notify/prefs", response_model=NotifyPrefs, dependencies=[Depends(require_token)])
async def set_notify_prefs(prefs: NotifyPrefs) -> NotifyPrefs:
    db.set_setting("notify_prefs", prefs.model_dump())
    return prefs


# --------------------------------------------------------------------------- #
# Client UI state shared across devices (circles, board, tags, ...)
# --------------------------------------------------------------------------- #
# Only these top-level keys are stored; device-specific things (open view,
# theme, calm) stay in each browser.
UI_STATE_KEYS = frozenset({"avatarOverrides", "circlePos", "board", "personMeta", "handledTurn",
                           "snoozed", "archived", "pinned"})
UI_STATE_MAX_BYTES = 512 * 1024


@app.get("/ui/state")
async def get_ui_state() -> dict:
    return db.get_setting("ui_state", {}) or {}


@app.patch("/ui/state", dependencies=[Depends(require_token)])
async def patch_ui_state(request: Request) -> dict:
    """Merge the given top-level keys into the stored state (other keys untouched),
    so two devices editing different things don't overwrite each other."""
    raw = await request.body()
    if len(raw) > UI_STATE_MAX_BYTES:
        raise HTTPException(status_code=413, detail="ui state too large")
    try:
        patch = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="body must be JSON")
    if not isinstance(patch, dict):
        raise HTTPException(status_code=400, detail="body must be a JSON object")
    unknown = set(patch) - UI_STATE_KEYS
    if unknown:
        raise HTTPException(status_code=400, detail=f"unknown keys: {', '.join(sorted(unknown))}")
    state = db.get_setting("ui_state", {}) or {}
    state.update(patch)
    if len(json.dumps(state)) > UI_STATE_MAX_BYTES:
        raise HTTPException(status_code=413, detail="ui state too large")
    db.set_setting("ui_state", state)
    return state


@app.get("/link-preview")
async def link_preview(url: str) -> Response:
    """Title/description/site for a public web link in a message (see linkpreview
    for the safety rules). 204 when there's nothing to show or the URL isn't allowed."""
    if len(url) > 2048:
        return Response(status_code=204)
    data = await linkpreview.fetch_preview(url)
    if not data:
        return Response(status_code=204)
    return JSONResponse(data, headers={"Cache-Control": "private, max-age=86400"})


@app.get("/channels", response_model=list[ChannelInfo])
async def channels() -> list[ChannelInfo]:
    return [ChannelInfo(name=name, configured=ch.configured) for name, ch in registry.all().items()]


@app.post("/messages/send", response_model=EnqueueResponse, status_code=202,
          dependencies=[Depends(require_token)])
async def send_message(req: SendRequest) -> EnqueueResponse:
    if registry.get(req.channel) is None:
        raise HTTPException(
            status_code=404,
            detail=f"channel '{req.channel}' not enabled. Enabled: {', '.join(registry.names()) or '(none)'}",
        )
    # Rich options ride along in `extras`; a plain text send stores no extras.
    extras = {k: v for k, v in {
        "reply_to": req.reply_to,
        "effect": req.effect,
        "subject": req.subject,
        "rich": req.rich,
    }.items() if v}
    msg_id = db.enqueue(channel=req.channel, peer=req.to, body=req.body,
                        title=req.title, extras=extras or None)
    # Delivered asynchronously by the worker; poll GET /messages/{id} for status.
    return EnqueueResponse(id=msg_id, channel=req.channel, to=req.to, status="queued")


@app.post("/messages/react", response_model=EnqueueResponse, status_code=202,
          dependencies=[Depends(require_token)])
async def react_message(req: ReactRequest) -> EnqueueResponse:
    """Queue a tapback on an existing message (iMessage Private API)."""
    if registry.get(req.channel) is None:
        raise HTTPException(
            status_code=404,
            detail=f"channel '{req.channel}' not enabled. Enabled: {', '.join(registry.names()) or '(none)'}",
        )
    extras = {"selected_guid": req.target, "reaction": req.reaction, "part_index": req.part_index}
    body = f"[reaction {req.reaction} -> {req.target}]"
    msg_id = db.enqueue(channel=req.channel, peer=req.to, body=body, kind="react", extras=extras)
    return EnqueueResponse(id=msg_id, channel=req.channel, to=req.to, status="queued")


@app.post("/messages/attachment", dependencies=[Depends(require_token)])
async def send_attachment(to: str = Form(...), file: UploadFile = File(...)) -> dict:
    """Send a photo/video/file to a chat. Sent synchronously (not queued): if the
    bridge is down this returns an error the client can surface, rather than
    silently holding a binary in the queue."""
    ch = _imessage()
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    res = await ch.send_attachment(
        to, data, file.filename or "attachment", file.content_type or "application/octet-stream"
    )
    if not res.ok:
        raise HTTPException(status_code=502 if res.transient else 400, detail=res.error or "attachment send failed")
    invalidate_conversations()
    return {"ok": True, "guid": res.provider_id}


@app.post("/conversations/new", dependencies=[Depends(require_token)])
async def new_conversation(req: NewChatRequest) -> dict:
    """Start a new iMessage chat with an address by sending the first message."""
    ch = _imessage()
    res, guid = await ch.create_chat(req.address, req.message)
    if not res.ok:
        raise HTTPException(status_code=502 if res.transient else 400, detail=res.error or "could not start chat")
    invalidate_conversations()
    return {"ok": True, "guid": guid}


@app.get("/messages", response_model=list[MessageRecord])
async def list_messages(limit: int = 50, status: str | None = None) -> list[MessageRecord]:
    limit = max(1, min(limit, 500))
    return [MessageRecord(**row) for row in db.recent(limit, status=status)]


@app.get("/messages/{msg_id}", response_model=MessageRecord)
async def get_message(msg_id: int) -> MessageRecord:
    row = db.get(msg_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"message {msg_id} not found")
    return MessageRecord(**row)


# --- client-facing reads (proxy + clean BlueBubbles data) -------------------

# Conversation list cache. Building it means asking BlueBubbles for a wide window
# of chats (its own recency sort is unreliable), which takes seconds and gets
# slower while the Mac is busy; every open device polls it. So the hub serves a
# cached copy instantly and refreshes in the background: right after an inbound
# webhook or a send, and whenever the copy is older than _CONV_TTL. Concurrent
# refreshes share one fetch.
_CONV_FETCH_N = 500
_CONV_TTL = 30.0
_conv_cache: dict = {"at": 0.0, "data": None, "task": None}


async def _fetch_conversations() -> list[dict]:
    ch = _imessage()
    chats = await ch.list_chats(limit=_CONV_FETCH_N, offset=0)
    cmap = await contacts_map(ch)
    out = [clean_conversation(c, cmap) for c in chats]
    out.sort(key=lambda c: c["last_date"] or 0, reverse=True)
    _conv_cache.update(at=time.monotonic(), data=out)
    return out


def _refresh_conversations() -> asyncio.Task:
    """Start a refresh unless one is already running; return the running task."""
    task = _conv_cache.get("task")
    if task is None or task.done():
        task = asyncio.create_task(_fetch_conversations())
        task.add_done_callback(lambda t: t.exception())  # don't warn on an unobserved failure
        _conv_cache["task"] = task
    return task


def invalidate_conversations() -> None:
    """Something changed (a message arrived or was sent): refresh in the background."""
    _conv_cache["at"] = 0.0
    try:
        _refresh_conversations()
    except RuntimeError:  # no running loop (tests calling this synchronously)
        pass


@app.get("/conversations")
async def conversations(limit: int = 50, include_filtered: bool = False,
                        include_archived: bool = False) -> list[dict]:
    """Recent conversations, newest first. Filters SMS spam/archived by default.
    Served from a cache that refreshes in the background (see above)."""
    limit = max(1, min(limit, 500))
    data = _conv_cache["data"]
    try:
        if data is None:
            data = await _refresh_conversations()          # first load: wait for it
        elif time.monotonic() - _conv_cache["at"] > _CONV_TTL:
            _refresh_conversations()                         # stale: serve now, refresh behind
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"bluebubbles read failed: {exc}")
    out = data
    if not include_filtered:
        out = [c for c in out if not c["filtered"]]
    if not include_archived:
        out = [c for c in out if not c["archived"]]
    return out[:limit]


# Who's typing right now, from BlueBubbles "typing-indicator" webhooks:
# chat guid -> monotonic time the indicator expires (a stale one fades on its own).
_typing: dict[str, float] = {}
_TYPING_TTL = 25.0


@app.get("/conversations/{guid:path}/typing")
async def conversation_typing(guid: str) -> dict:
    until = _typing.get(guid)
    return {"typing": bool(until and until > time.monotonic())}


@app.post("/conversations/{guid:path}/read", dependencies=[Depends(require_token)])
async def conversation_read(guid: str) -> dict:
    """Mark a conversation read on the Mac (like opening it in Messages)."""
    try:
        ok = await _imessage().mark_read(guid)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"mark read failed: {exc}")
    if ok:
        invalidate_conversations()
    return {"ok": ok}


@app.post("/conversations/{guid:path}/typing", dependencies=[Depends(require_token)])
async def conversation_set_typing(guid: str, request: Request) -> dict:
    """Show or clear your typing bubble in this conversation. Body: {"on": bool}."""
    body = await request.json()
    try:
        ok = await _imessage().set_typing(guid, bool(body.get("on")))
    except httpx.HTTPError:
        ok = False   # best-effort: typing bubbles never block anything
    return {"ok": ok}


@app.get("/conversations/{guid:path}/messages")
async def conversation_messages(guid: str, limit: int = 50, offset: int = 0) -> list[dict]:
    """Messages in one conversation, newest first."""
    ch = _imessage()
    limit = max(1, min(limit, 200))
    try:
        # iCloud-synced histories can arrive out of date-order, so fetch a wide
        # window and sort by date to return the true most-recent messages.
        raw = await ch.get_chat_messages(guid, limit=max(min(limit * 4, 300), 200), offset=max(offset, 0))
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"bluebubbles read failed: {exc}")
    msgs = [clean_message(m) for m in raw]
    msgs.sort(key=lambda m: m["date"] or 0, reverse=True)
    msgs = msgs[:limit]
    # Resolve each inbound message's sender name (so group threads show who said what).
    try:
        cmap = await contacts_map(ch)
        for m in msgs:
            if not m["from_me"]:
                m["sender"] = resolve_handle(m.get("handle"), cmap)
    except httpx.HTTPError:
        pass
    return msgs


@app.get("/conversations/{guid:path}/suggest", response_model=SuggestResponse,
         dependencies=[Depends(require_token)])
async def suggest_reply(guid: str, steer: str | None = None, tzo: int = 0) -> SuggestResponse:
    """Draft 1-3 replies in the user's voice (opt-in; needs ANTHROPIC_API_KEY).

    Optional `steer` lets the user ask for a specific kind of reply, e.g.
    "politely decline and suggest next week".
    """
    if not suggest.api_key():
        raise HTTPException(
            status_code=503,
            detail="suggestions not configured: set ANTHROPIC_API_KEY on the hub",
        )
    ch = _imessage()
    try:
        raw = await ch.get_chat_messages(guid, limit=40, offset=0)
        chats = await ch.list_chats(limit=60, offset=0)
        cmap = await contacts_map(ch)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"bluebubbles read failed: {exc}")

    # Conversation context: real messages only (no tapbacks), oldest-first, last ~20.
    msgs = [clean_message(m) for m in raw]
    convo = [m for m in msgs if not m["reaction_to"] and (m["text"] or "").strip()]
    convo.sort(key=lambda m: m["date"] or 0)
    thread = convo[-20:]

    # Voice samples: my messages in this thread + my recent last-messages elsewhere.
    samples: list[str] = [m["text"].strip() for m in convo if m["from_me"] and m["text"].strip()]
    for c in chats:
        lm = c.get("lastMessage")
        if not lm:
            continue
        lc = clean_message(lm)
        if lc["from_me"] and lc["reaction_to"] is None and lc["text"].strip():
            samples.append(lc["text"].strip())
    # Dedupe (case-insensitive), keep sendable-length lines, cap the set.
    seen: set[str] = set()
    voice: list[str] = []
    for s in samples:
        if 2 <= len(s) <= 200 and s.lower() not in seen:
            seen.add(s.lower())
            voice.append(s)
    voice = voice[:40]

    target = next((c for c in chats if c.get("guid") == guid), None)
    name = clean_conversation(target, cmap)["name"] if target else "them"

    try:
        # tzo = the phone's UTC offset in minutes, so dates in the prompt are local.
        suggestions = await suggest.generate(name, thread, voice, (steer or "")[:300],
                                             tz_offset_minutes=max(-840, min(840, tzo)))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"claude api error {exc.response.status_code}: {exc.response.text[:200]}")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"claude api request failed: {exc}")
    return SuggestResponse(suggestions=suggestions)


@app.get("/attachments/{guid:path}")
async def attachment(guid: str, w: int | None = None) -> Response:
    """Proxy an iMessage attachment's bytes so the client can show media
    same-origin (keeps the BlueBubbles password server-side). Behind the passkey
    gate like everything else. `w` asks BlueBubbles for an image resized to that
    width: a phone-sized preview loads far faster than the camera original."""
    ch = _imessage()
    width = max(120, min(1600, w)) if w else None
    try:
        content, ctype = await ch.download_attachment(guid, width=width)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"attachment fetch failed: {exc}")
    # An attachment never changes; keep it on this device only (private photos).
    return Response(content=content, media_type=ctype,
                    headers={"Cache-Control": "private, max-age=604800, immutable"})


@app.get("/contacts")
async def contacts() -> list[dict]:
    """All contacts (name + handles) for name/face resolution in the client."""
    ch = _imessage()
    try:
        raw = await ch.list_contacts()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"bluebubbles read failed: {exc}")
    return [clean_contact(c) for c in raw or []]


# --- people: hub-owned, editable contact records (source of truth) ----------

@app.get("/people", response_model=list[Person])
async def list_people() -> list[Person]:
    return people_svc.list_all()


@app.post("/people", response_model=Person, status_code=201,
          dependencies=[Depends(require_token)])
async def create_person(data: PersonCreate) -> Person:
    return people_svc.create(data)


@app.post("/people/import", dependencies=[Depends(require_token)])
async def import_people() -> dict:
    """Seed people from the Mac's address book (BlueBubbles /contact). Only adds
    contacts not already present, so manual edits survive a re-import."""
    ch = _imessage()
    try:
        raw = await ch.list_contacts()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"bluebubbles read failed: {exc}")
    added = 0
    for c in raw or []:
        clean = clean_contact(c)
        pid = clean["id"]
        if not pid or people_svc.get(pid):
            continue
        handles = [
            Handle(kind="email" if "@" in h else "phone", value=h) for h in clean["handles"]
        ]
        people_svc.create(
            PersonCreate(id=pid, display_name=clean["name"], handles=handles, source="imported")
        )
        added += 1
    return {"imported": added, "total": len(raw or [])}


@app.get("/people/{pid}", response_model=Person)
async def get_person(pid: str) -> Person:
    p = people_svc.get(pid)
    if p is None:
        raise HTTPException(status_code=404, detail=f"person '{pid}' not found")
    return p


@app.patch("/people/{pid}", response_model=Person, dependencies=[Depends(require_token)])
async def update_person(pid: str, patch: PersonUpdate) -> Person:
    p = people_svc.update(pid, patch)
    if p is None:
        raise HTTPException(status_code=404, detail=f"person '{pid}' not found")
    return p


@app.delete("/people/{pid}", status_code=204, dependencies=[Depends(require_token)])
async def delete_person(pid: str) -> Response:
    if not people_svc.delete(pid):
        raise HTTPException(status_code=404, detail=f"person '{pid}' not found")
    return Response(status_code=204)


@app.post("/webhooks/{channel_name}")
async def inbound_webhook(
    channel_name: str,
    request: Request,
    x_hub_token: str | None = Header(default=None),
    token: str | None = None,
) -> dict:
    # Webhook senders (e.g. BlueBubbles) can't set custom headers, so accept the
    # token either in the X-Hub-Token header or as a ?token= query parameter.
    expected = settings.hub_api_token
    if not expected:
        # With passkey auth on, this route skips the session gate, so it must
        # never be left open: refuse rather than accept unauthenticated posts.
        if auth.enabled():
            raise HTTPException(status_code=503, detail="HUB_API_TOKEN must be set to receive webhooks")
    elif not any(t and hmac.compare_digest(t, expected) for t in (x_hub_token, token)):
        raise HTTPException(status_code=401, detail="invalid or missing token (X-Hub-Token header or ?token=)")
    channel = registry.get(channel_name)
    if channel is None:
        raise HTTPException(status_code=404, detail=f"channel '{channel_name}' not enabled")
    payload = await request.json()
    if channel_name == "imessage" and payload.get("type") == "typing-indicator":
        data = payload.get("data") or {}
        g = data.get("guid")
        if g:
            if data.get("display"):
                _typing[g] = time.monotonic() + _TYPING_TTL
            else:
                _typing.pop(g, None)
        return {"stored": False, "reason": "typing indicator"}
    if channel_name == "imessage":
        invalidate_conversations()   # a message arrived/changed: refresh the list cache
        for chat in (payload.get("data") or {}).get("chats") or []:
            _typing.pop(chat.get("guid"), None)   # their message landed: stop "typing…"
    inbound = channel.parse_inbound(payload)
    if inbound is None:
        return {"stored": False, "reason": "ignored by channel"}
    msg_id = db.log_inbound(
        channel=channel_name,
        peer=inbound.peer,
        body=inbound.body,
        provider_id=inbound.provider_id,
    )
    # Push a notification for an inbound iMessage (no-op unless a target is set),
    # subject to the user's notification preferences (off / quiet hours / muted chat).
    if settings.notify_on_inbound and channel_name == "imessage" and _should_notify(inbound.chat_guid):
        name = inbound.peer or "Someone"
        try:
            cmap = await contacts_map(channel)
            name = cmap.get((inbound.peer or "")[-10:], name) or name
        except Exception:
            pass
        preview = inbound.body.strip() or "📎 Attachment"
        _notify(f"{name}: {preview}", title="New message")
    return {"stored": True, "id": msg_id}


# Serve the built client at the root — registered LAST so every API route above
# takes precedence. Present only in the Docker image (guarded for local/dev runs).
# Python's mimetypes doesn't know .webmanifest; browsers want this type.
mimetypes.add_type("application/manifest+json", ".webmanifest")
_client_dist = Path(__file__).resolve().parent.parent / "client_dist"
if _client_dist.is_dir():
    app.mount("/", StaticFiles(directory=str(_client_dist), html=True), name="client")
