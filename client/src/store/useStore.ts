import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { CirclePos, Contact, Group, Message, PersonMeta, Ring, ViewId } from "../types";
import { hub, type NotifyPrefs } from "../lib/hub";
import { convToContact, dedupeContacts, emojiForReaction, hubThreadToMessages, mergePendingSends } from "../lib/adapt";
import { addGroup as addGroupFn, normalizeBoard, removeGroup as removeGroupFn } from "../lib/board";
import { turnMarker } from "../lib/turn";

type ThemeChoice = "light" | "dark" | null;
type Status = "idle" | "loading" | "ready" | "error";

interface AppState {
  // --- UI + local metadata (persisted) ---
  view: ViewId;
  theme: ThemeChoice;
  calm: boolean;
  activeContactId: string | null;

  avatarOverrides: Record<string, string>;
  circlePos: Record<string, CirclePos>;
  board: Group[] | null;
  personMeta: Record<string, PersonMeta>;
  // Conversations marked "no reply needed", keyed to the last message's timestamp
  // so a newer message clears the mark automatically.
  handledTurn: Record<string, number>;
  /** Snoozed chats: id -> time (ms) they come back. */
  snoozed: Record<string, number>;
  /** Archived chats: id -> the last-message time when archived (a new message brings it back). */
  archived: Record<string, number>;
  /** Pinned chats: id -> when pinned (ms), kept at the top of Lanes. */
  pinned: Record<string, number>;

  // --- hub data (not persisted; loaded each session) ---
  contacts: Contact[];
  status: Status;
  error: string | null;
  // iMessage bridge reachable? null = unknown (hub itself unreachable).
  bridgeOk: boolean | null;

  // A draft to prefill the composer with when a conversation opens (e.g. a
  // suggested reply picked on the Focus tab). Consumed once, then cleared.
  pendingDraft: string | null;
  // Whether the "new conversation" composer is open.
  composing: boolean;
  // Notification preferences (hub-side; the hub consults them when pushing).
  notifyPrefs: NotifyPrefs | null;
  notifOpen: boolean; // notification-settings modal open?

  setView: (v: ViewId) => void;
  toggleTheme: () => void;
  toggleCalm: () => void;
  openContact: (id: string | null) => void;
  openWithDraft: (id: string, text: string) => void;
  setPendingDraft: (text: string | null) => void;
  setComposing: (v: boolean) => void;
  setNotifOpen: (v: boolean) => void;
  loadNotifyPrefs: () => Promise<void>;
  saveNotifyPrefs: (patch: Partial<NotifyPrefs>) => Promise<void>;
  toggleChatNotify: (guid: string) => Promise<void>;
  setTempOverride: (guid: string, action: "notify" | "mute", untilMs: number) => Promise<void>;
  clearOverride: (guid: string) => Promise<void>;

  setAvatar: (id: string, emoji: string) => void;
  setCirclePos: (id: string, pos: CirclePos) => void;
  setRing: (id: string, ring: Ring) => void;
  removeFromCircles: (id: string) => void;
  getBoard: () => Group[];
  setBoard: (groups: Group[]) => void;
  moveToGroup: (id: string, groupName: string) => void;
  addGroup: (name: string) => void;
  removeGroup: (name: string) => void;
  setPersonMeta: (id: string, patch: Partial<PersonMeta>) => void;
  addTag: (id: string, tag: string) => void;
  removeTag: (id: string, tag: string) => void;
  markHandled: (id: string) => void;
  unmarkHandled: (id: string) => void;
  snooze: (id: string, until: number) => void;
  archive: (id: string) => void;
  bringBack: (id: string) => void;
  togglePin: (id: string) => void;

  loadData: () => Promise<void>;
  loadHealth: () => Promise<void>;
  loadThread: (id: string) => Promise<void>;
  sendMessage: (id: string, text: string, replyTo?: string, rich?: string, effect?: string) => Promise<void>;
  sendAttachment: (id: string, file: File) => Promise<void>;
  retrySend: (id: string, localId: string) => Promise<void>;
  startConversation: (address: string, message: string) => Promise<string | null>;
  reactTo: (id: string, targetGuid: string, reaction: string) => Promise<void>;
}

// Re-exported so existing imports (e.g. BoardView) keep working unchanged.
export { normalizeBoard };

const people = (contacts: Contact[]) => contacts.filter((c) => c.lane === "people");

// Optimistic-send plumbing (module-level; not persisted).
let _lidSeq = 0;
const newLocalId = () => `l${Date.now()}_${_lidSeq++}`;
// Holds the File for a failed attachment so "retry" can re-send it.
const pendingFiles = new Map<string, File>();

/** Append an optimistic message to a contact's thread. */
function appendMsg(contacts: Contact[], id: string, msg: Message): Contact[] {
  return contacts.map((c) => (c.id === id ? { ...c, thread: [...c.thread, msg] } : c));
}
/** Patch an optimistic message (matched by localId) in a contact's thread. */
function patchMsg(contacts: Contact[], id: string, localId: string, patch: Partial<Message>): Contact[] {
  return contacts.map((c) =>
    c.id !== id ? c : { ...c, thread: c.thread.map((m) => (m.localId === localId ? { ...m, ...patch } : m)) },
  );
}

export const useStore = create<AppState>()(
  persist(
    (set, get) => ({
      view: "circles",
      theme: null,
      calm: false,
      activeContactId: null,
      pendingDraft: null,
      composing: false,
      notifyPrefs: null,
      notifOpen: false,
      avatarOverrides: {},
      circlePos: {},
      board: null,
      personMeta: {},
      handledTurn: {},
      snoozed: {},
      archived: {},
      pinned: {},

      contacts: [],
      status: "idle",
      error: null,
      bridgeOk: null,

      setView: (v) => set({ view: v }),
      // Cycle Synthwave (null) -> light -> dark -> Synthwave.
      toggleTheme: () =>
        set((s) => {
          const order: ThemeChoice[] = [null, "light", "dark"];
          const next = order[(order.indexOf(s.theme ?? null) + 1) % order.length];
          return { theme: next };
        }),
      toggleCalm: () => set((s) => ({ calm: !s.calm })),
      openContact: (id) => set({ activeContactId: id, pendingDraft: null }),
      openWithDraft: (id, text) => set({ activeContactId: id, pendingDraft: text }),
      setPendingDraft: (text) => set({ pendingDraft: text }),
      setComposing: (v) => set({ composing: v }),
      setNotifOpen: (v) => set({ notifOpen: v }),
      loadNotifyPrefs: async () => {
        try {
          set({ notifyPrefs: await hub.notifyPrefs() });
        } catch {
          /* leave null; UI falls back to defaults */
        }
      },
      saveNotifyPrefs: async (patch) => {
        const cur: NotifyPrefs = get().notifyPrefs ?? {
          enabled: true, hours_mode: "always", active_start: null, active_end: null,
          people_mode: "all", allowed: [], muted: [], overrides: {}, tz_offset_minutes: 0,
        };
        // Always stamp the client's current UTC offset so active hours are local.
        const next: NotifyPrefs = { ...cur, ...patch, tz_offset_minutes: -new Date().getTimezoneOffset() };
        set({ notifyPrefs: next }); // optimistic
        try {
          set({ notifyPrefs: await hub.setNotifyPrefs(next) });
        } catch {
          /* keep optimistic; a later load reconciles */
        }
      },
      // Toggle whether a chat notifies, honoring the current people mode:
      // "all" flips its mute membership; "selected" flips its allow membership.
      toggleChatNotify: async (guid) => {
        const p = get().notifyPrefs;
        // A permanent choice clears any timed override for that chat.
        const overrides = { ...(p?.overrides ?? {}) };
        delete overrides[guid];
        if (!p || p.people_mode !== "selected") {
          const muted = p?.muted ?? [];
          await get().saveNotifyPrefs({
            muted: muted.includes(guid) ? muted.filter((g) => g !== guid) : [...muted, guid],
            overrides,
          });
        } else {
          const allowed = p.allowed;
          await get().saveNotifyPrefs({
            allowed: allowed.includes(guid) ? allowed.filter((g) => g !== guid) : [...allowed, guid],
            overrides,
          });
        }
      },
      setTempOverride: async (guid, action, untilMs) => {
        const p = get().notifyPrefs;
        await get().saveNotifyPrefs({
          overrides: { ...(p?.overrides ?? {}), [guid]: { action, until: untilMs } },
        });
      },
      clearOverride: async (guid) => {
        const p = get().notifyPrefs;
        if (!p?.overrides?.[guid]) return;
        const overrides = { ...p.overrides };
        delete overrides[guid];
        await get().saveNotifyPrefs({ overrides });
      },

      setAvatar: (id, emoji) =>
        set((s) => ({ avatarOverrides: { ...s.avatarOverrides, [id]: emoji } })),
      setCirclePos: (id, pos) =>
        set((s) => ({ circlePos: { ...s.circlePos, [id]: pos } })),
      setRing: (id, ring) =>
        set((s) => ({
          circlePos: { ...s.circlePos, [id]: { c: ring, a: s.circlePos[id]?.a ?? -Math.PI / 2 } },
        })),
      removeFromCircles: (id) =>
        set((s) => {
          const next = { ...s.circlePos };
          delete next[id];
          return { circlePos: next };
        }),

      getBoard: () => normalizeBoard(get().board, people(get().contacts)),
      setBoard: (groups) => set({ board: groups }),
      moveToGroup: (id, groupName) =>
        set((s) => {
          const b = normalizeBoard(s.board, people(s.contacts)).map((g) => ({
            name: g.name,
            ids: g.ids.filter((x) => x !== id),
          }));
          const target = b.find((g) => g.name === groupName) ?? b[0];
          if (target) target.ids.push(id);
          return { board: b };
        }),
      addGroup: (name) => set((s) => ({ board: addGroupFn(s.board, people(s.contacts), name) })),
      removeGroup: (name) => set((s) => ({ board: removeGroupFn(s.board, people(s.contacts), name) })),
      setPersonMeta: (id, patch) =>
        set((s) => ({ personMeta: { ...s.personMeta, [id]: { ...s.personMeta[id], ...patch } } })),
      addTag: (id, tag) =>
        set((s) => {
          const t = tag.trim();
          const cur = s.personMeta[id]?.tags ?? [];
          if (!t || cur.includes(t)) return {};
          return { personMeta: { ...s.personMeta, [id]: { ...s.personMeta[id], tags: [...cur, t] } } };
        }),
      removeTag: (id, tag) =>
        set((s) => {
          const cur = s.personMeta[id]?.tags ?? [];
          return {
            personMeta: {
              ...s.personMeta,
              [id]: { ...s.personMeta[id], tags: cur.filter((x) => x !== tag) },
            },
          };
        }),
      markHandled: (id) =>
        set((s) => {
          const c = s.contacts.find((x) => x.id === id);
          if (!c) return {};
          return { handledTurn: { ...s.handledTurn, [id]: turnMarker(c) } };
        }),
      snooze: (id, until) =>
        set((s) => {
          const { [id]: _a, ...archived } = s.archived;
          return { snoozed: { ...s.snoozed, [id]: until }, archived };
        }),
      archive: (id) =>
        set((s) => {
          const c = s.contacts.find((x) => x.id === id);
          const { [id]: _s, ...snoozed } = s.snoozed;
          return { archived: { ...s.archived, [id]: c?.lastDate ?? 0 }, snoozed };
        }),
      togglePin: (id) =>
        set((s) => {
          if (id in s.pinned) {
            const { [id]: _p, ...pinned } = s.pinned;
            return { pinned };
          }
          return { pinned: { ...s.pinned, [id]: Date.now() } };
        }),
      bringBack: (id) =>
        set((s) => {
          const { [id]: _s, ...snoozed } = s.snoozed;
          const { [id]: _a, ...archived } = s.archived;
          return { snoozed, archived };
        }),
      unmarkHandled: (id) =>
        set((s) => {
          const { [id]: _drop, ...rest } = s.handledTurn;
          return { handledTurn: rest };
        }),

      loadData: async () => {
        set((s) => ({ status: s.contacts.length ? s.status : "loading" }));
        try {
          const convs = await hub.conversations(200);
          // One row per person (collapses an iMessage + SMS chat for the same
          // contact); conversations arrive newest-first, so the most recent wins.
          const next = dedupeContacts(convs.map(convToContact));
          set((s) => {
            // Keep already-loaded threads so an open conversation doesn't flicker.
            const prev = new Map(s.contacts.map((c) => [c.id, c.thread]));
            return {
              contacts: next.map((c) => ({ ...c, thread: prev.get(c.id) ?? c.thread })),
              status: "ready",
              error: null,
            };
          });
        } catch (e) {
          set((s) => ({ status: s.contacts.length ? "ready" : "error", error: String(e) }));
        }
      },

      loadHealth: async () => {
        try {
          const h = await hub.health();
          set({ bridgeOk: (h.channels?.imessage ?? "") === "ok" });
        } catch {
          set({ bridgeOk: null }); // hub unreachable — the footer already surfaces that
        }
      },

      loadThread: async (id) => {
        try {
          const server = hubThreadToMessages(await hub.messages(id, 50));
          set((s) => ({
            // Preserve just-sent bubbles until the hub indexes them, so a sent
            // message doesn't flicker out and back between polls.
            contacts: s.contacts.map((c) =>
              c.id === id ? { ...c, thread: mergePendingSends(server, c.thread) } : c,
            ),
          }));
        } catch {
          /* keep whatever thread we have */
        }
      },

      sendMessage: async (id, text, replyTo, rich, effect) => {
        const t = text.trim();
        if (!t) return;
        const lid = newLocalId();
        // Optimistic append; the next poll reconciles with the real message.
        set((s) => ({
          contacts: appendMsg(s.contacts, id, { localId: lid, from: "me", text: t, time: "Today", pending: "sending", effect }),
        }));
        try {
          // iMessage delivers the plain `body`; `rich` (Markdown) rides along for
          // channels that support formatting. Only sent when formatting is present.
          const opts: Record<string, unknown> = {};
          if (replyTo) opts.reply_to = replyTo;
          if (rich && rich !== t) opts.rich = rich;
          if (effect) opts.effect = effect;
          await hub.send(id, t, opts);
          // queued OK — clear the spinner; the next poll swaps in the real message.
          set((s) => ({ contacts: patchMsg(s.contacts, id, lid, { pending: undefined }) }));
        } catch {
          set((s) => ({ contacts: patchMsg(s.contacts, id, lid, { pending: "failed" }) }));
        }
      },

      sendAttachment: async (id, file) => {
        const lid = newLocalId();
        pendingFiles.set(lid, file);
        const url = URL.createObjectURL(file); // local preview until the hub serves it
        set((s) => ({
          contacts: appendMsg(s.contacts, id, {
            localId: lid, from: "me", text: "", time: "Today", pending: "sending",
            attachments: [{ url, mime: file.type, name: file.name }],
          }),
        }));
        try {
          await hub.sendAttachment(id, file);
          pendingFiles.delete(lid);
          // Clear the spinner; refresh so the hub-served copy replaces the local preview.
          set((s) => ({ contacts: patchMsg(s.contacts, id, lid, { pending: undefined }) }));
          get().loadThread(id);
        } catch {
          set((s) => ({ contacts: patchMsg(s.contacts, id, lid, { pending: "failed" }) }));
        }
      },

      retrySend: async (id, localId) => {
        const c = get().contacts.find((x) => x.id === id);
        const msg = c?.thread.find((m) => m.localId === localId);
        if (!msg) return;
        set((s) => ({ contacts: patchMsg(s.contacts, id, localId, { pending: "sending" }) }));
        try {
          const file = pendingFiles.get(localId);
          if (file) {
            await hub.sendAttachment(id, file);
            pendingFiles.delete(localId);
            set((s) => ({ contacts: patchMsg(s.contacts, id, localId, { pending: undefined }) }));
            get().loadThread(id);
          } else {
            await hub.send(id, msg.text, msg.effect ? { effect: msg.effect } : {});
            set((s) => ({ contacts: patchMsg(s.contacts, id, localId, { pending: undefined }) }));
          }
        } catch {
          set((s) => ({ contacts: patchMsg(s.contacts, id, localId, { pending: "failed" }) }));
        }
      },

      startConversation: async (address, message) => {
        const a = address.trim();
        const m = message.trim();
        if (!a || !m) return null;
        try {
          const res = await hub.newConversation(a, m);
          const guid = res.guid ?? null;
          await get().loadData();
          if (guid) get().openContact(guid);
          return guid;
        } catch {
          return null;
        }
      },

      reactTo: async (id, targetGuid, reaction) => {
        // Optimistic: drop the emoji onto the target bubble now; the next poll
        // reconciles against what BlueBubbles actually recorded.
        const emoji = emojiForReaction(reaction);
        if (emoji) {
          set((s) => ({
            contacts: s.contacts.map((c) =>
              c.id !== id
                ? c
                : {
                    ...c,
                    thread: c.thread.map((m) =>
                      m.guid === targetGuid
                        ? { ...m, reactions: [...new Set([...(m.reactions ?? []), emoji])] }
                        : m,
                    ),
                  },
            ),
          }));
        }
        try {
          await hub.react(id, targetGuid, reaction);
        } catch {
          /* ignore; caller can retry */
        }
      },
    }),
    {
      name: "customcomms",
      // Only local metadata is persisted; conversations/contacts come from the hub.
      partialize: (s) => ({
        view: s.view,
        theme: s.theme,
        calm: s.calm,
        avatarOverrides: s.avatarOverrides,
        circlePos: s.circlePos,
        board: s.board,
        personMeta: s.personMeta,
        handledTurn: s.handledTurn,
        snoozed: s.snoozed,
        archived: s.archived,
        pinned: s.pinned,
      }),
    },
  ),
);
