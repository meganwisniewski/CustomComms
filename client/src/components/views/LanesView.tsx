import { useMemo, useState } from "react";
import { useStore } from "../../store/useStore";
import { ageLabel } from "../../lib/format";
import { needsTurn } from "../../lib/turn";
import { Avatar } from "../Avatar";
import { isArchived, isSetAside, shortTime, snoozedUntil } from "../../lib/setaside";
import { useNow } from "../../lib/useNow";
import type { Lane } from "../../types";

const LANES: [Lane | "pinned", string][] = [
  ["pinned", "Pinned"],
  ["people", "People you want to hear from"],
  ["feed", "The feed — browse when you have time"],
  ["trail", "Paper trail — codes, receipts, rarely"],
];

export function LanesView() {
  const open = useStore((s) => s.openContact);
  const contacts = useStore((s) => s.contacts);
  const handledTurn = useStore((s) => s.handledTurn);
  const markHandled = useStore((s) => s.markHandled);
  const snoozed = useStore((s) => s.snoozed);
  const archived = useStore((s) => s.archived);
  const bringBack = useStore((s) => s.bringBack);
  const pinned = useStore((s) => s.pinned);
  const now = useNow();
  const aside = (c: (typeof contacts)[number]) => isSetAside(c, snoozed, archived, now);
  const setAside = contacts.filter(aside);
  const isPinned = (c: (typeof contacts)[number]) => c.id in pinned && !aside(c);
  const [turnOnly, setTurnOnly] = useState(false);
  const [query, setQuery] = useState("");

  const isTurn = (c: (typeof contacts)[number]) => needsTurn(c, handledTurn);
  const awaiting = useMemo(
    () => contacts.filter((c) => needsTurn(c, handledTurn) && !isSetAside(c, snoozed, archived, now)).length,
    [contacts, handledTurn, snoozed, archived, now],
  );
  const q = query.trim().toLowerCase();
  const matches = (c: (typeof contacts)[number]) =>
    !q || c.name.toLowerCase().includes(q) || c.snippet.toLowerCase().includes(q);

  return (
    <>
      <div className="subcap">Sorted by what it is — real people up top, noise tucked away.</div>
      <div className="lanetools">
        <input
          className="lanesearch"
          type="search"
          placeholder="Search people & messages…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <button className="btn" aria-pressed={turnOnly} onClick={() => setTurnOnly((v) => !v)}>
          ↩ Your turn{awaiting ? ` · ${awaiting}` : ""}
        </button>
      </div>
      <div className="lanes">
        {LANES.map(([lane, title]) => {
          let items =
            lane === "pinned"
              ? contacts.filter(isPinned).sort((a, b) => pinned[a.id] - pinned[b.id])
              : contacts.filter((c) => c.lane === lane && !aside(c) && !isPinned(c));
          if (turnOnly) items = items.filter(isTurn);
          if (q) items = items.filter(matches);
          if (lane !== "pinned") items = [...items].sort((a, b) => Number(isTurn(b)) - Number(isTurn(a)));
          if (!items.length) return null;
          return (
            <div className="lane" key={lane}>
              <div className="lh">{title}</div>
              {items.map((c) => {
                const turn = isTurn(c);
                return (
                  <div className={"lrow" + (turn ? " awaits" : "")} key={c.id} onClick={() => open(c.id)}>
                    <Avatar contact={c} />
                    <div style={{ minWidth: 0 }}>
                      <div className="nm">{c.name}</div>
                      <div className="sn">{c.snippet}</div>
                    </div>
                    <div className="rmeta">
                      {turn && (
                        <div className="turnrow">
                          <button
                            className="handled"
                            title="No reply needed — clear 'your turn'"
                            aria-label="Mark handled — no reply needed"
                            onClick={(e) => {
                              e.stopPropagation(); // don't open the conversation
                              markHandled(c.id);
                            }}
                          >
                            ✓
                          </button>
                          <span className="turn">your turn</span>
                        </div>
                      )}
                      <span className="rt">{ageLabel(c.age)}</span>
                    </div>
                  </div>
                );
              })}
            </div>
          );
        })}
        {setAside.length > 0 && !turnOnly && (
          <details className="lane aside">
            <summary className="lh">Set aside · {setAside.length}</summary>
            {setAside.map((c) => {
              const until = snoozedUntil(c, snoozed, now);
              const when = until
                ? `Back ${new Date(until).toDateString() === new Date(now).toDateString() ? "" : "tomorrow "}at ${shortTime(until)}`
                : isArchived(c, archived) ? "Archived · returns when they write" : "";
              return (
                <div className="lrow" key={c.id} onClick={() => open(c.id)}>
                  <Avatar contact={c} />
                  <div style={{ minWidth: 0 }}>
                    <div className="nm">{c.name}</div>
                    <div className="sn">{when}</div>
                  </div>
                  <div className="rmeta">
                    <button
                      className="chip"
                      onClick={(e) => { e.stopPropagation(); bringBack(c.id); }}
                    >
                      Bring back
                    </button>
                  </div>
                </div>
              );
            })}
          </details>
        )}
        {turnOnly && awaiting === 0 && (
          <div className="subcap">You're all caught up — nothing's waiting on you.</div>
        )}
        {q && !contacts.some(matches) && <div className="subcap">No matches for “{query}”.</div>}
      </div>
    </>
  );
}
