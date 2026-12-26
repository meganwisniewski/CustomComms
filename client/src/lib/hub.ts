/**
 * Hub API client. Talks to the CustomComms hub (FastAPI on the Pi).
 *
 * Base URL: VITE_HUB_URL in dev (e.g. http://100.115.237.105:8000); empty in
 * production, where the hub serves this app same-origin. Token: VITE_HUB_TOKEN
 * is sent on write calls (the hub's /messages/* endpoints require it).
 */
const env = import.meta.env as unknown as Record<string, string | undefined>;
const BASE = (env.VITE_HUB_URL ?? "").replace(/\/$/, "");
const TOKEN = env.VITE_HUB_TOKEN ?? "";

function authHeaders(json = false): Record<string, string> {
  const h: Record<string, string> = {};
  if (json) h["content-type"] = "application/json";
  if (TOKEN) h["X-Hub-Token"] = TOKEN;
  return h;
}

/** When the hub's passkey gate rejects us, bounce to the login page. */
function on401(status: number): void {
  if (status === 401 && typeof window !== "undefined" && window.location.pathname !== "/login") {
    window.location.href = "/login";
  }
}

async function getJSON<T>(path: string): Promise<T> {
  const r = await fetch(BASE + path, { headers: authHeaders(), credentials: "include" });
  if (!r.ok) { on401(r.status); throw new Error(`GET ${path} -> HTTP ${r.status}: ${await r.text().catch(() => "")}`); }
  return r.json() as Promise<T>;
}

async function postJSON<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(BASE + path, {
    method: "POST",
    headers: authHeaders(true),
    credentials: "include",
    body: JSON.stringify(body),
  });
  if (!r.ok) { on401(r.status); throw new Error(`POST ${path} -> HTTP ${r.status}: ${await r.text().catch(() => "")}`); }
  return r.json() as Promise<T>;
}

async function patchJSON<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(BASE + path, {
    method: "PATCH",
    headers: authHeaders(true),
    credentials: "include",
    body: JSON.stringify(body),
  });
  if (!r.ok) { on401(r.status); throw new Error(`PATCH ${path} -> HTTP ${r.status}: ${await r.text().catch(() => "")}`); }
  return r.json() as Promise<T>;
}

async function putJSON<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(BASE + path, {
    method: "PUT",
    headers: authHeaders(true),
    credentials: "include",
    body: JSON.stringify(body),
  });
  if (!r.ok) { on401(r.status); throw new Error(`PUT ${path} -> HTTP ${r.status}: ${await r.text().catch(() => "")}`); }
  return r.json() as Promise<T>;
}

export interface TempOverride {
  action: "notify" | "mute";
  until: number; // epoch ms
}
export interface NotifyPrefs {
  enabled: boolean;
  hours_mode: "always" | "window";
  active_start: string | null;
  active_end: string | null;
  people_mode: "all" | "selected";
  allowed: string[];
  muted: string[];
  overrides: Record<string, TempOverride>;
  tz_offset_minutes: number;
}

/** An unexpired timed override for a chat, if any. */
export function activeOverride(guid: string, p: NotifyPrefs | null): TempOverride | null {
  const ov = p?.overrides?.[guid];
  return ov && ov.until > Date.now() ? ov : null;
}

/** Would a given chat notify? Timed override wins; else the people rule. (Ignores hours/enabled.) */
export function chatNotifies(guid: string, p: NotifyPrefs | null): boolean {
  const ov = activeOverride(guid, p);
  if (ov) return ov.action === "notify";
  if (!p) return true;
  return p.people_mode === "selected" ? p.allowed.includes(guid) : !p.muted.includes(guid);
}

export interface HubConversation {
  guid: string;
  name: string;
  identifier: string | null;
  is_group: boolean;
  participants: string[];
  archived: boolean;
  filtered: boolean;
  last_message: { text: string; from_me: boolean; date: number | null; is_reaction: boolean } | null;
  last_date: number | null;
  unread: boolean;
}

export interface HubMessage {
  guid: string;
  text: string;
  from_me: boolean;
  date: number | null;
  delivered: boolean;
  read: boolean;
  handle: string | null;
  reply_to: string | null;
  effect: string | null;
  reaction_to: string | null;
  reaction_type: string | number | null;
  has_attachments: boolean;
  attachments?: { guid: string; mime: string; name: string }[];
  sender?: string; // resolved name of an inbound message's sender (for groups)
}

/** Same-origin URL to an iMessage attachment's bytes (served by the hub proxy). */
export function attachmentUrl(guid: string): string {
  return `${BASE}/attachments/${encodeURIComponent(guid)}`;
}

export interface LinkPreview {
  url: string;
  title: string;
  description: string;
  site: string;
}

export interface HubContact {
  id: string;
  name: string;
  handles: string[];
  avatar: string | null;
}

export const hub = {
  health: () =>
    getJSON<{ status: string; channels: Record<string, string>; queued: number }>(`/health`),
  conversations: (limit = 40) => getJSON<HubConversation[]>(`/conversations?limit=${limit}`),
  messages: (guid: string, limit = 50) =>
    getJSON<HubMessage[]>(`/conversations/${encodeURIComponent(guid)}/messages?limit=${limit}`),
  contacts: () => getJSON<HubContact[]>(`/contacts`),
  send: (to: string, body: string, opts: Record<string, unknown> = {}) =>
    postJSON(`/messages/send`, { channel: "imessage", to, body, ...opts }),
  react: (to: string, target: string, reaction: string) =>
    postJSON(`/messages/react`, { channel: "imessage", to, target, reaction }),
  suggest: (guid: string, steer?: string) =>
    getJSON<{ suggestions: string[] }>(
      `/conversations/${encodeURIComponent(guid)}/suggest` +
        // tzo: local UTC offset in minutes, so the hub dates messages in your time zone.
        `?tzo=${-new Date().getTimezoneOffset()}` +
        (steer && steer.trim() ? `&steer=${encodeURIComponent(steer.trim())}` : ""),
    ),
  sendAttachment: async (to: string, file: File): Promise<{ ok: boolean; guid?: string }> => {
    const fd = new FormData();
    fd.append("to", to);
    fd.append("file", file);
    const r = await fetch(BASE + "/messages/attachment", { method: "POST", headers: authHeaders(), credentials: "include", body: fd });
    if (!r.ok) { on401(r.status); throw new Error(`attachment -> HTTP ${r.status}: ${await r.text().catch(() => "")}`); }
    return r.json();
  },
  newConversation: (address: string, message: string) =>
    postJSON<{ ok: boolean; guid?: string }>(`/conversations/new`, { address, message }),
  notifyPrefs: () => getJSON<NotifyPrefs>(`/notify/prefs`),
  setNotifyPrefs: (p: NotifyPrefs) => putJSON<NotifyPrefs>(`/notify/prefs`, p),
  /** Title/description for a public link, or null (hub answers 204). */
  linkPreview: async (url: string): Promise<LinkPreview | null> => {
    const r = await fetch(`${BASE}/link-preview?url=${encodeURIComponent(url)}`, { credentials: "include" });
    if (r.status === 204 || !r.ok) return null;
    return (await r.json()) as LinkPreview;
  },
  /** Mark a conversation read on the Mac (clears badges, sends read receipt if on). */
  markRead: (guid: string) => postJSON<{ ok: boolean }>(`/conversations/${encodeURIComponent(guid)}/read`, {}),
  /** Show/clear your typing bubble in a conversation. */
  setTyping: (guid: string, on: boolean) =>
    postJSON<{ ok: boolean }>(`/conversations/${encodeURIComponent(guid)}/typing`, { on }),
  /** Is the other person typing right now? */
  typing: (guid: string) => getJSON<{ typing: boolean }>(`/conversations/${encodeURIComponent(guid)}/typing`),
  /** Settings shared across devices (circles, board, tags…). */
  uiState: () => getJSON<Record<string, unknown>>(`/ui/state`),
  patchUiState: (patch: Record<string, unknown>) => patchJSON<Record<string, unknown>>(`/ui/state`, patch),
};
