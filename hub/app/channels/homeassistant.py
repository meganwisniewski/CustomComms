"""Home Assistant push channel: notifications via the HA companion app.

Calls ``notify.<target>`` on a Home Assistant instance with a long-lived access
token. ``to`` is the notify service name, e.g. ``mobile_app_megs_iphone_baby``.
Talking to HA over the home network keeps notification content local up to
HA itself (from there the companion app's push path applies).
"""
from __future__ import annotations

import re

import httpx

from ..config import settings
from .base import Channel, SendResult

_SERVICE_RE = re.compile(r"^[a-z0-9_]+$")


class HomeAssistantChannel(Channel):
    name = "homeassistant"

    def __init__(self) -> None:
        self.base_url = settings.ha_url.rstrip("/")
        self.token = settings.ha_token

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.token)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    async def send(self, to: str | None, body: str, *, title: str | None = None,
                   reply_to: str | None = None, effect: str | None = None,
                   subject: str | None = None) -> SendResult:
        if not self.configured:
            return SendResult(ok=False, transient=True, error="homeassistant not configured (HA_URL / HA_TOKEN)")
        if not to or not _SERVICE_RE.match(to):
            return SendResult(ok=False, transient=False,
                              error="homeassistant send requires 'to' = a notify service name")
        payload: dict = {"message": body}
        if title:
            payload["title"] = title
        # Group CustomComms notifications together on iOS/Android.
        payload["data"] = {"group": "customcomms"}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(f"{self.base_url}/api/services/notify/{to}",
                                         json=payload, headers=self._headers())
            resp.raise_for_status()
            return SendResult(ok=True)
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            # 401/403 (bad token) and 400/404 (unknown service) won't fix themselves.
            return SendResult(ok=False, transient=code >= 500,
                              error=f"homeassistant http {code}: {exc.response.text[:200]}")
        except httpx.HTTPError as exc:
            # HA restarting / unreachable: keep it queued and retry.
            return SendResult(ok=False, transient=True, error=f"homeassistant request failed: {exc}")

    async def health(self) -> str:
        if not self.configured:
            return "unconfigured"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self.base_url}/api/", headers=self._headers())
            return "ok" if resp.status_code == 200 else f"http {resp.status_code}"
        except httpx.HTTPError as exc:
            return f"unreachable: {exc}"
