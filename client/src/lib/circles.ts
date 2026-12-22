/** Circles are opt-in: only people the user has placed appear on the dial. */
import type { CirclePos, Contact } from "../types";

export const RING_NAMES = { 1: "Closest", 2: "Close", 3: "Orbit" } as const;

/** People (not groups or shortcodes) the user has added to a ring. */
export function placedPeople(contacts: Contact[], circlePos: Record<string, CirclePos>): Contact[] {
  return contacts.filter((c) => c.lane === "people" && circlePos[c.id] !== undefined);
}

/** People for the "Add people" picker: name/preview search, most recent first. */
export function pickerPeople(contacts: Contact[], query: string): Contact[] {
  const q = query.trim().toLowerCase();
  return contacts
    .filter((c) => c.lane === "people")
    .filter((c) => !q || c.name.toLowerCase().includes(q))
    .sort((a, b) => (b.lastDate ?? 0) - (a.lastDate ?? 0));
}
