/** Date helpers for the calm "today" header (date only — never counts). */

/** "Monday" + "December 21" for the header. `locale` is for tests. */
export function headerDate(d: Date, locale?: string): { weekday: string; date: string } {
  return {
    weekday: d.toLocaleDateString(locale, { weekday: "long" }),
    date: d.toLocaleDateString(locale, { month: "long", day: "numeric" }),
  };
}

/** Milliseconds from `now` until the next local midnight (at least 1s). */
export function msUntilMidnight(now: Date): number {
  const next = new Date(now);
  next.setHours(24, 0, 0, 0);
  return Math.max(1000, next.getTime() - now.getTime());
}
