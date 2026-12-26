"""iMessage channel via a BlueBubbles server running on a Mac.

The hub runs on the Pi; to originate an iMessage it calls a BlueBubbles server
(https://bluebubbles.app/) which drives Messages.app on Apple hardware and
exposes a REST API. ``to`` is a chat GUID (e.g. "iMessage;-;+15551234567").

BlueBubbles auth is a shared password passed as the ``password`` query param.

Plain text goes out via the AppleScript method. Rich features — inline replies,
screen/bubble effects, subjects, and tapbacks — require the Private API
(enabled on the server, which needs SIP disabled on the Mac).
"""
from __future__ import annotations

import logging
import urllib.parse

import httpx

from ..config import settings
from .base import Channel, InboundMessage, SendResult

log = logging.getLogger("hub.imessage")

# Friendly effect name -> Apple effect identifier. Callers may also pass a raw
# "com.apple.*" identifier, which is used as-is.
EFFECTS = {
    # bubble effects
    "slam": "com.apple.MobileSMS.expressivesend.impact",
    "loud": "com.apple.MobileSMS.expressivesend.loud",
    "gentle": "com.apple.MobileSMS.expressivesend.gentle",
    "invisible-ink": "com.apple.MobileSMS.expressivesend.invisibleink",
    "invisibleink": "com.apple.MobileSMS.expressivesend.invisibleink",
    # screen effects
    "echo": "com.apple.messages.effect.CKEchoEffect",
    "spotlight": "com.apple.messages.effect.CKSpotlightEffect",
    "balloons": "com.apple.messages.effect.CKHappyBirthdayEffect",
    "confetti": "com.apple.messages.effect.CKConfettiEffect",
    "love": "com.apple.messages.effect.CKHeartEffect",
    "lasers": "com.apple.messages.effect.CKLasersEffect",
    "fireworks": "com.apple.messages.effect.CKFireworksEffect",
    "celebration": "com.apple.messages.effect.CKSparklesEffect",
}
# NB: "shooting star" has no confirmed effectId in any BlueBubbles source, so it
# is deliberately omitted. A raw "com.apple.*" id can still be passed through.

# Tapback reactions BlueBubbles accepts. Prefix with "-" to remove one.
REACTIONS = {"love", "like", "dislike", "laugh", "emphasize", "question"}


class IMessageChannel(Channel):
    name = "imessage"

    def __init__(self) -> None:
        # Primary = the Mac's Tailscale address (encrypted). Optional fallback =
        # its home-network address, used only while the primary is unreachable
        # (e.g. Tailscale on the Mac dropped but the Mac and BlueBubbles are up).
        self.primary_url = settings.bluebubbles_url.rstrip("/")
        self.fallback_url = settings.bluebubbles_fallback_url.rstrip("/")
        self.base_url = self.primary_url
        self.password = settings.bluebubbles_password
        self.default_guid = settings.bluebubbles_default_guid

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.password)

    def _params(self) -> dict[str, str]:
        return {"password": self.password}

    def _resolve_effect(self, effect: str) -> str | None:
        """Map a friendly name to an Apple effect id; pass raw ids through; else None."""
        if effect in EFFECTS:
            return EFFECTS[effect]
        if effect.startswith("com.apple"):
            return effect
        return None

    async def _post(self, path: str, payload: dict) -> SendResult:
        """POST to BlueBubbles and turn the outcome into a SendResult."""
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(url, params=self._params(), json=payload)
            resp.raise_for_status()
            data = resp.json()
            provider_id = (data.get("data") or {}).get("guid")
            return SendResult(ok=True, provider_id=provider_id)
        except httpx.HTTPStatusError as exc:
            # 4xx = permanent (bad chat GUID, auth); 5xx = transient (server hiccup).
            transient = exc.response.status_code >= 500
            return SendResult(
                ok=False,
                transient=transient,
                error=f"bluebubbles http {exc.response.status_code}: {exc.response.text[:200]}",
            )
        except httpx.HTTPError as exc:
            # Connection refused/timeout — the Mac is asleep or BlueBubbles is down.
            # Store-and-forward: keep it queued and retry.
            return SendResult(ok=False, transient=True, error=f"bluebubbles unreachable: {exc}")

    async def send(
        self,
        to: str | None,
        body: str,
        *,
        title: str | None = None,
        reply_to: str | None = None,
        effect: str | None = None,
        subject: str | None = None,
    ) -> SendResult:
        if not self.configured:
            # Waiting on config counts as transient — keep the message queued.
            return SendResult(
                ok=False,
                transient=True,
                error="imessage not configured (BLUEBUBBLES_URL / BLUEBUBBLES_PASSWORD missing)",
            )
        guid = to or self.default_guid
        if not guid:
            return SendResult(ok=False, transient=False,
                              error="imessage send requires 'to' (a chat GUID)")

        effect_id = None
        if effect:
            effect_id = self._resolve_effect(effect)
            if effect_id is None:
                return SendResult(ok=False, transient=False,
                                  error=f"unknown effect '{effect}' (known: {', '.join(sorted(EFFECTS))})")

        # Rich features (reply/effect/subject) require the Private API method;
        # plain text uses AppleScript, which needs no SIP changes.
        rich = bool(reply_to or effect_id or subject)
        temp_guid = f"hub-{abs(hash((guid, body, reply_to, effect_id, subject)))}"
        payload: dict = {
            "chatGuid": guid,
            "message": body,
            "method": "private-api" if rich else "apple-script",
            "tempGuid": temp_guid,
        }
        if reply_to:
            payload["selectedMessageGuid"] = reply_to
            payload["partIndex"] = 0
        if effect_id:
            payload["effectId"] = effect_id
        if subject:
            payload["subject"] = subject

        return await self._post("/api/v1/message/text", payload)

    async def send_attachment(
        self, to: str | None, data: bytes, filename: str, content_type: str
    ) -> SendResult:
        """Send a file/photo/video as an iMessage attachment (sent synchronously)."""
        if not self.configured:
            return SendResult(ok=False, transient=True, error="imessage not configured")
        guid = to or self.default_guid
        if not guid:
            return SendResult(ok=False, transient=False, error="attachment send requires 'to'")
        temp_guid = f"hub-att-{abs(hash((guid, filename, len(data))))}"
        form = {"chatGuid": guid, "tempGuid": temp_guid, "name": filename, "method": "private-api"}
        files = {"attachment": (filename, data, content_type or "application/octet-stream")}
        url = f"{self.base_url}/api/v1/message/attachment"
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(url, params=self._params(), data=form, files=files)
            resp.raise_for_status()
            pid = (resp.json().get("data") or {}).get("guid")
            return SendResult(ok=True, provider_id=pid)
        except httpx.HTTPStatusError as exc:
            return SendResult(ok=False, transient=exc.response.status_code >= 500,
                              error=f"bluebubbles http {exc.response.status_code}: {exc.response.text[:200]}")
        except httpx.HTTPError as exc:
            return SendResult(ok=False, transient=True, error=f"bluebubbles unreachable: {exc}")

    async def create_chat(self, address: str, message: str) -> tuple[SendResult, str | None]:
        """Start a new iMessage chat with an address, sending the first message.
        Returns (result, new chat GUID)."""
        if not self.configured:
            return SendResult(ok=False, transient=True, error="imessage not configured"), None
        temp_guid = f"hub-new-{abs(hash((address, message)))}"
        payload = {
            "addresses": [address],
            "message": message,
            "service": "iMessage",
            "method": "private-api",
            "tempGuid": temp_guid,
        }
        url = f"{self.base_url}/api/v1/chat/new"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, params=self._params(), json=payload)
            resp.raise_for_status()
            data = resp.json().get("data") or {}
            return SendResult(ok=True), data.get("guid")
        except httpx.HTTPStatusError as exc:
            return SendResult(ok=False, transient=exc.response.status_code >= 500,
                              error=f"bluebubbles http {exc.response.status_code}: {exc.response.text[:200]}"), None
        except httpx.HTTPError as exc:
            return SendResult(ok=False, transient=True, error=f"bluebubbles unreachable: {exc}"), None

    async def react(
        self,
        to: str | None,
        selected_guid: str,
        reaction: str,
        *,
        part_index: int = 0,
    ) -> SendResult:
        if not self.configured:
            return SendResult(
                ok=False, transient=True,
                error="imessage not configured (BLUEBUBBLES_URL / BLUEBUBBLES_PASSWORD missing)",
            )
        guid = to or self.default_guid
        if not guid:
            return SendResult(ok=False, transient=False,
                              error="imessage react requires 'to' (a chat GUID)")
        if not selected_guid:
            return SendResult(ok=False, transient=False,
                              error="imessage react requires 'target' (the message GUID to react to)")
        if not reaction or reaction.lstrip("-") not in REACTIONS:
            return SendResult(
                ok=False, transient=False,
                error=f"unknown reaction '{reaction}' (use one of {', '.join(sorted(REACTIONS))}, "
                      f"optionally prefixed with '-' to remove)",
            )
        payload = {
            "chatGuid": guid,
            "selectedMessageGuid": selected_guid,
            "reaction": reaction,
            "partIndex": part_index,
        }
        return await self._post("/api/v1/message/react", payload)

    # --- reads (for the client-facing API) ----------------------------------

    async def _get(self, path: str, params: dict | None = None):
        q = self._params()
        if params:
            q.update(params)
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(f"{self.base_url}{path}", params=q)
        resp.raise_for_status()
        return resp.json().get("data")

    async def list_chats(self, limit: int = 100, offset: int = 0) -> list[dict]:
        """BlueBubbles chat/query with the last message + participants populated."""
        body = {
            "limit": limit,
            "offset": offset,
            "with": ["lastMessage", "participants"],
            "sort": "lastmessage",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(f"{self.base_url}/api/v1/chat/query",
                                     params=self._params(), json=body)
        resp.raise_for_status()
        return resp.json().get("data") or []

    async def get_chat_messages(self, chat_guid: str, limit: int = 50, offset: int = 0) -> list[dict]:
        """Messages in a chat, newest first (by date).

        Prefer the message/query endpoint, which sorts by message date — so a
        recent message isn't hidden behind iCloud-imported history (that history
        imports with recent row-order but old dates, which the per-chat endpoint's
        row-order sort surfaces ahead of genuinely newer messages). Fall back to
        the per-chat GET endpoint if message/query is unavailable.
        """
        body = {
            "chatGuid": chat_guid,
            "limit": limit,
            "offset": offset,
            "with": ["attachment", "handle"],
            "sort": "DESC",
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{self.base_url}/api/v1/message/query", params=self._params(), json=body
                )
            resp.raise_for_status()
            return resp.json().get("data") or []
        except httpx.HTTPError:
            enc = urllib.parse.quote(chat_guid, safe="")
            data = await self._get(
                f"/api/v1/chat/{enc}/message",
                {"limit": limit, "offset": offset, "with": "attachment,handle", "sort": "DESC"},
            )
            return data or []

    async def mark_read(self, chat_guid: str) -> bool:
        """Mark a chat read on the Mac (clears badges; sends a read receipt if the
        account has those on). Private API."""
        enc = urllib.parse.quote(chat_guid, safe="")
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(f"{self.base_url}/api/v1/chat/{enc}/read", params=self._params())
        return resp.status_code == 200

    async def set_typing(self, chat_guid: str, on: bool) -> bool:
        """Show (on) or clear the typing bubble on the other side. Private API."""
        enc = urllib.parse.quote(chat_guid, safe="")
        async with httpx.AsyncClient(timeout=10.0) as client:
            method = client.post if on else client.delete
            resp = await method(f"{self.base_url}/api/v1/chat/{enc}/typing", params=self._params())
        return resp.status_code == 200

    async def download_attachment(self, guid: str, width: int | None = None) -> tuple[bytes, str]:
        """Fetch an attachment's bytes (+ content-type) from BlueBubbles so the
        hub can serve media same-origin to the client, keeping the password server-side."""
        enc = urllib.parse.quote(guid, safe="")
        params = self._params()
        if width:
            params["width"] = str(width)   # BlueBubbles resizes images server-side
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.get(
                f"{self.base_url}/api/v1/attachment/{enc}/download", params=params
            )
        resp.raise_for_status()
        return resp.content, resp.headers.get("content-type", "application/octet-stream")

    async def list_contacts(self) -> list[dict]:
        return await self._get("/api/v1/contact") or []

    async def _ping(self, base: str) -> str:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{base}/api/v1/ping", params=self._params())
            return "ok" if resp.status_code == 200 else f"http {resp.status_code}"
        except httpx.HTTPError as exc:
            return f"unreachable: {exc}"

    async def health(self) -> str:
        """Ping the bridge, failing over between the Tailscale (primary) and
        home-network (fallback) addresses. Runs every minute from the bridge
        monitor, so a switch happens within about a minute either way."""
        if not self.configured:
            return "unconfigured"
        if not self.fallback_url:
            return await self._ping(self.base_url)
        # Prefer the encrypted primary whenever it answers.
        primary = await self._ping(self.primary_url)
        if primary == "ok":
            if self.base_url != self.primary_url:
                log.warning("bluebubbles: primary address reachable again; switching back")
                self.base_url = self.primary_url
            return "ok"
        fallback = await self._ping(self.fallback_url)
        if fallback == "ok":
            if self.base_url != self.fallback_url:
                log.warning("bluebubbles: primary unreachable (%s); using home-network fallback", primary)
                self.base_url = self.fallback_url
            return "ok"
        return primary

    def parse_inbound(self, payload: dict) -> InboundMessage | None:
        # BlueBubbles webhook: {"type": "new-message", "data": {...}}
        if payload.get("type") != "new-message":
            return None
        data = payload.get("data") or {}
        if data.get("isFromMe"):
            return None
        handle = (data.get("handle") or {}).get("address")
        chats = data.get("chats") or []
        chat_guid = chats[0].get("guid") if chats and isinstance(chats[0], dict) else None
        return InboundMessage(
            peer=handle,
            body=data.get("text") or "",
            provider_id=data.get("guid"),
            chat_guid=chat_guid,
        )
