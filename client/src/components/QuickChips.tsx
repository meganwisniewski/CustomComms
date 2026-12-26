import { useStore } from "../store/useStore";
import { isArchived, laterToday, shortTime, snoozedUntil, tomorrowMorning } from "../lib/setaside";
import type { Contact } from "../types";
import { useNow } from "../lib/useNow";

/** Later today · Tomorrow · Archive — set a chat aside without losing it. */
export function QuickChips({ contact, onDone }: { contact: Contact; onDone?: () => void }) {
  const snoozed = useStore((s) => s.snoozed);
  const archived = useStore((s) => s.archived);
  const snooze = useStore((s) => s.snooze);
  const archive = useStore((s) => s.archive);
  const bringBack = useStore((s) => s.bringBack);
  const pinned = useStore((s) => s.pinned);
  const togglePin = useStore((s) => s.togglePin);
  const isPinned = contact.id in pinned;
  const now = new Date(useNow());
  const until = snoozedUntil(contact, snoozed, now.getTime());
  const arch = isArchived(contact, archived);

  if (until || arch) {
    const day = until && new Date(until).toDateString() !== now.toDateString() ? "tomorrow " : "";
    return (
      <div className="quickchips" role="group" aria-label="Set aside">
        <span className="qcnote">{arch ? "Archived until they write again" : `Snoozed until ${day}${shortTime(until!)}`}</span>
        <button className="chip" onClick={() => bringBack(contact.id)}>Bring back</button>
      </div>
    );
  }
  const later = laterToday(now);
  const tomorrow = tomorrowMorning(now);
  const act = (fn: () => void) => () => { fn(); onDone?.(); };
  return (
    <div className="quickchips" role="group" aria-label="Pin or set aside">
      <button className="chip" aria-pressed={isPinned} onClick={() => togglePin(contact.id)}>
        📌 {isPinned ? "Pinned" : "Pin"}
      </button>
      <button className="chip" onClick={act(() => snooze(contact.id, later))}>Later today · {shortTime(later)}</button>
      <button className="chip" onClick={act(() => snooze(contact.id, tomorrow))}>Tomorrow · {shortTime(tomorrow)}</button>
      <button className="chip" onClick={act(() => archive(contact.id))}>Archive</button>
    </div>
  );
}
