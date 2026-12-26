/** Keep circles, board, tags, emoji avatars and "handled" marks the same on
 *  every device by storing them in the hub. View, theme and Calm stay per device. */
import { hub } from "./hub";
import { useStore } from "../store/useStore";

export const SYNC_KEYS = ["circlePos", "board", "avatarOverrides", "personMeta", "handledTurn", "snoozed", "archived", "pinned"] as const;
export type SyncKey = (typeof SYNC_KEYS)[number];
type Bag = Partial<Record<SyncKey, unknown>>;

/** Holds something worth keeping (not null/undefined, not an empty object or list). */
export function meaningful(v: unknown): boolean {
  if (v === null || v === undefined) return false;
  if (Array.isArray(v)) return v.length > 0;
  if (typeof v === "object") return Object.keys(v as object).length > 0;
  return true;
}

/** On first contact: the hub wins where it has something; otherwise this device's
 *  value is uploaded, so whatever a device already set up is never lost. */
export function reconcile(local: Bag, remote: Bag): { apply: Bag; push: Bag } {
  const apply: Bag = {};
  const push: Bag = {};
  for (const k of SYNC_KEYS) {
    if (meaningful(remote[k])) {
      if (JSON.stringify(remote[k]) !== JSON.stringify(local[k])) apply[k] = remote[k];
    } else if (meaningful(local[k])) {
      push[k] = local[k];
    }
  }
  return { apply, push };
}

/** Later refreshes: take the hub's value for keys with no unsent local change. */
export function remoteChanges(local: Bag, remote: Bag, pending: Set<SyncKey>): Bag {
  const out: Bag = {};
  for (const k of SYNC_KEYS) {
    if (pending.has(k) || !(k in remote)) continue;
    if (JSON.stringify(remote[k]) !== JSON.stringify(local[k])) out[k] = remote[k];
  }
  return out;
}

const pick = (s: Record<string, unknown>): Bag => Object.fromEntries(SYNC_KEYS.map((k) => [k, s[k]])) as Bag;

export function startUiSync(): () => void {
  const pending = new Set<SyncKey>();
  let applying = false;
  let ready = false;
  let timer: ReturnType<typeof setTimeout> | null = null;

  const apply = (bag: Bag) => {
    if (!Object.keys(bag).length) return;
    applying = true;
    useStore.setState(bag as never);
    applying = false;
  };

  const flush = async () => {
    timer = null;
    if (!pending.size) return;
    const keys = [...pending];
    const s = useStore.getState() as unknown as Record<string, unknown>;
    const patch = Object.fromEntries(keys.map((k) => [k, s[k] ?? null]));
    keys.forEach((k) => pending.delete(k));
    try {
      await hub.patchUiState(patch);
    } catch {
      keys.forEach((k) => pending.add(k)); // try again shortly
      timer = setTimeout(flush, 30_000);
    }
  };

  const unsub = useStore.subscribe((s, prev) => {
    if (applying) return;
    const now = s as unknown as Record<string, unknown>;
    const was = prev as unknown as Record<string, unknown>;
    let changed = false;
    for (const k of SYNC_KEYS) if (now[k] !== was[k]) { pending.add(k); changed = true; }
    if (changed && ready) {
      if (timer) clearTimeout(timer);
      timer = setTimeout(flush, 800);
    }
  });

  const pull = async () => {
    try {
      const remote = (await hub.uiState()) as Bag;
      const local = pick(useStore.getState() as unknown as Record<string, unknown>);
      if (!ready) {
        const { apply: a, push } = reconcile(local, remote);
        apply(a);
        ready = true;
        for (const k of Object.keys(push) as SyncKey[]) pending.add(k);
        if (pending.size) void flush();
      } else {
        apply(remoteChanges(local, remote, pending));
      }
    } catch {
      /* hub unreachable: keep working locally, retry on the next pull */
    }
  };

  void pull();
  const onVis = () => { if (document.visibilityState === "visible") void pull(); };
  document.addEventListener("visibilitychange", onVis);
  const iv = setInterval(() => { if (document.visibilityState === "visible") void pull(); }, 60_000);
  return () => {
    unsub();
    document.removeEventListener("visibilitychange", onVis);
    clearInterval(iv);
    if (timer) clearTimeout(timer);
  };
}
