/** Informational lines for a person's details: never "overdue", just facts. */
import type { Cadence } from "../types";
import { ageLabel } from "./format";

export const CADENCES: { value: Cadence; label: string; phrase: string }[] = [
  { value: "weekly", label: "Weekly", phrase: "every week" },
  { value: "2w", label: "Every 2 weeks", phrase: "every 2 weeks" },
  { value: "monthly", label: "Monthly", phrase: "every month" },
  { value: "fewmonths", label: "Every few months", phrase: "every few months" },
  { value: "none", label: "No rhythm", phrase: "" },
];

/** "You'd like to talk every 2 weeks · last message 3w ago" (or just the last message). */
export function rhythmLine(cadence: Cadence | undefined, ageDays: number): string {
  const last = ageDays < 1 ? "last message today" : `last message ${ageLabel(ageDays)} ago`;
  const c = CADENCES.find((x) => x.value === cadence);
  return c && c.phrase ? `You'd like to talk ${c.phrase} · ${last}` : last.charAt(0).toUpperCase() + last.slice(1);
}

/** "March 4 · in 69 days" / "today" for a YYYY-MM-DD birthday (year ignored). */
export function birthdayLine(iso: string | undefined, now: Date, locale?: string): string {
  const m = iso?.match(/^\d{4}-(\d{2})-(\d{2})$/);
  if (!m) return "";
  const month = Number(m[1]) - 1, day = Number(m[2]);
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  let next = new Date(now.getFullYear(), month, day);
  if (next < today) next = new Date(now.getFullYear() + 1, month, day);
  const days = Math.round((next.getTime() - today.getTime()) / 86_400_000);
  const label = next.toLocaleDateString(locale, { month: "long", day: "numeric" });
  return days === 0 ? `${label} · today` : `${label} · in ${days} day${days === 1 ? "" : "s"}`;
}
