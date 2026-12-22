import { useState } from "react";
import { createPortal } from "react-dom";
import { useStore } from "../store/useStore";
import { pickerPeople, RING_NAMES } from "../lib/circles";
import { Avatar } from "./Avatar";
import type { Ring } from "../types";

const RINGS: Ring[] = [1, 2, 3];

/** Opt people in (or out) of the Circles dial: search, then tap a ring chip. */
export function CirclePicker({ onClose }: { onClose: () => void }) {
  const contacts = useStore((s) => s.contacts);
  const circlePos = useStore((s) => s.circlePos);
  const setRing = useStore((s) => s.setRing);
  const remove = useStore((s) => s.removeFromCircles);
  const [query, setQuery] = useState("");
  const list = pickerPeople(contacts, query);

  // Portal into .overlay-root so the sheet stays pinned to the screen (a Calm
  // filter on the view would otherwise become its positioning frame).
  const root = document.querySelector(".overlay-root") ?? document.body;
  return createPortal(
    <>
      <div className="scrim" onClick={onClose} />
      <div className="sheet" role="dialog" aria-label="Add people to your circles">
        <div className="nchead">
          <div className="nctitle">Your circles</div>
          <button className="closex" onClick={onClose} aria-label="Done">✕</button>
        </div>
        <input
          className="ncinput"
          type="search"
          placeholder="Search people…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="pickerlist">
          {list.map((c) => {
            const ring = circlePos[c.id]?.c;
            return (
              <div className="pickrow" key={c.id}>
                <Avatar contact={c} />
                <div className="pickname">{c.name}</div>
                <div className="chips">
                  {RINGS.map((r) => (
                    <button
                      key={r}
                      className="chip"
                      aria-pressed={ring === r}
                      onClick={() => setRing(c.id, r)}
                    >
                      {RING_NAMES[r]}
                    </button>
                  ))}
                  {ring !== undefined && (
                    <button className="chip quiet" onClick={() => remove(c.id)}>
                      Remove
                    </button>
                  )}
                </div>
              </div>
            );
          })}
          {!list.length && <div className="nchint">No one matches “{query}”.</div>}
        </div>
      </div>
    </>,
    root,
  );
}
