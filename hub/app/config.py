"""Environment-driven configuration for the hub."""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Core
    channels_enabled: str = "ntfy"
    hub_database_path: str = "/data/hub.db"
    hub_api_token: str = ""

    # Delivery queue / retry (store-and-forward)
    hub_poll_interval_seconds: float = 5.0   # how often the worker scans for due messages
    hub_max_attempts: int = 12               # give up after this many *permanent* failures
    hub_backoff_base_seconds: float = 5.0    # first retry delay
    hub_backoff_max_seconds: float = 300.0   # cap; a sleeping Mac is retried at this cadence

    # Passkey (WebAuthn) authentication. Auth turns ON only when auth_rp_id is set
    # (so the app stays reachable on the tailnet until you deliberately enable it).
    auth_rp_id: str = ""                 # the HTTPS hostname, e.g. "ubuntu.tailXXXX.ts.net"
    auth_origin: str = ""                # full origin; defaults to https://<auth_rp_id>
    auth_setup_token: str = ""           # one-time secret to register the first passkey

    # iMessage / BlueBubbles
    bluebubbles_url: str = ""
    bluebubbles_password: str = ""
    # Optional home-network address of the same BlueBubbles server, used only
    # while bluebubbles_url (Tailscale) is unreachable. e.g. http://192.168.12.198:1234
    bluebubbles_fallback_url: str = ""
    bluebubbles_default_guid: str = ""

    # ntfy
    ntfy_url: str = "https://ntfy.sh"
    ntfy_token: str = ""
    ntfy_topic: str = ""                      # topic for push notifications; empty = off

    # Home Assistant (push via the HA companion app). Preferred over ntfy when set.
    ha_url: str = ""                          # e.g. http://192.168.12.229:8123
    ha_token: str = ""                        # long-lived access token
    ha_notify_target: str = ""                # notify service, e.g. mobile_app_megs_iphone_baby

    # Notifications / monitoring (no-ops unless a notification target is set)
    notify_on_inbound: bool = True            # push when a new iMessage arrives
    bridge_alerts: bool = True                # push when the iMessage bridge goes down / recovers
    bridge_check_interval_seconds: float = 60.0

    @property
    def enabled_channels(self) -> list[str]:
        return [c.strip().lower() for c in self.channels_enabled.split(",") if c.strip()]


settings = Settings()
