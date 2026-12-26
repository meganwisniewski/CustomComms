/** Quick actions that set a chat aside without losing it.
 *  - Snooze ("Later today", "Tomorrow"): hidden until that time, then back.
 *  - Archive: hidden until the person writes again (tied to the last message
 *    at the moment of archiving, like "handled").
 *  Nothing is deleted; set-aside chats are always listed in "Set aside". */
import type { Contact } from "../types";

/** "Later today": 6 pm if it's before 5 pm, otherwise three hours from now. */
export function laterToday(now: Date): number {
  const six = new Date(now);
  six.setHours(18, 0, 0, 0);
  return now.getHours() < 17 ? six.getTime() : now.getTime() + 3 * 3_600_000;
}

/** "Tomorrow": 9 am the next day. */
export function tomorrowMorning(now: Date): number {
  const d = new Date(now);
  d.setDate(d.getDate() + 1);
  d.setHours(9, 0, 0, 0);
  return d.getTime();
}

/** A short local time for a chip: "6 pm", "8:30 pm". */
export function shortTime(ms: number, locale?: string): string {
  const d = new Date(ms);
  const s = d.toLocaleTimeString(locale, { hour: "numeric", minute: d.getMinutes() ? "2-digit" : undefined });
  return s.replace(" AM", " am").replace(" PM", " pm");
}

export function snoozedUntil(c: Contact, snoozed: Record<string, number>, now: number): number | null {
  const u = snoozed[c.id];
  return u && u > now ? u : null;
}

export function isArchived(c: Contact, archived: Record<string, number>): boolean {
  return c.id in archived && archived[c.id] === (c.lastDate ?? 0);
}

export function isSetAside(c: Contact, snoozed: Record<string, number>, archived: Record<string, number>, now: number): boolean {
  return snoozedUntil(c, snoozed, now) !== null || isArchived(c, archived);
}
