import { useState } from "react";
import { createPortal } from "react-dom";
import { useStore } from "../store/useStore";
import { CADENCES, birthdayLine, rhythmLine } from "../lib/rhythm";
import { useNow } from "../lib/useNow";
import { Avatar } from "./Avatar";
import type { Contact } from "../types";

const EMOJI = ["🌷", "🌻", "🌙", "⭐", "🐱", "🐶", "🍵", "🎨", "🎧", "🌊"];

/** A person's details: emoji, keep-in-touch rhythm, birthday, tags, notes.
 *  Everything syncs across devices; nothing here is ever framed as overdue. */
export function PersonSheet({ contact, onClose }: { contact: Contact; onClose: () => void }) {
  const meta = useStore((s) => s.personMeta[contact.id]) ?? {};
  const avatar = useStore((s) => s.avatarOverrides[contact.id]);
  const setMeta = useStore((s) => s.setPersonMeta);
  const addTag = useStore((s) => s.addTag);
  const removeTag = useStore((s) => s.removeTag);
  const setAvatar = useStore((s) => s.setAvatar);
  const now = new Date(useNow(60_000));
  const [tag, setTag] = useState("");
  const root = document.querySelector(".overlay-root") ?? document.body;
  const bday = birthdayLine(meta.birthday, now);

  const submitTag = () => {
    if (tag.trim()) addTag(contact.id, tag);
    setTag("");
  };

  return createPortal(
    // Stop clicks bubbling (through React's portal) to the conversation behind.
    <div onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <div className="scrim personscrim" onClick={onClose} />
      <div className="sheet personsheet" role="dialog" aria-label={`About ${contact.name}`}>
        <div className="nchead">
          <div className="ptitle"><Avatar contact={contact} /> <span className="nctitle">{contact.name}</span></div>
          <button className="closex" onClick={onClose} aria-label="Done">✕</button>
        </div>
        <div className="personbody">
          <div className="nchint rline">{rhythmLine(meta.cadence, contact.age)}</div>

          <div className="nclabel">Picture</div>
          <div className="chips">
            {EMOJI.map((e) => (
              <button key={e} className="chip emo" aria-pressed={avatar === e} aria-label={`Use ${e}`} onClick={() => setAvatar(contact.id, e)}>
                {e}
              </button>
            ))}
            {avatar && (
              <button className="chip quiet" onClick={() => setAvatar(contact.id, "")}>Initials</button>
            )}
          </div>

          <div className="nclabel">Keep in touch</div>
          <div className="chips">
            {CADENCES.map((c) => (
              <button
                key={c.value}
                className="chip"
                aria-pressed={(meta.cadence ?? "none") === c.value}
                onClick={() => setMeta(contact.id, { cadence: c.value })}
              >
                {c.label}
              </button>
            ))}
          </div>

          <label className="nclabel" htmlFor="p-bday">Birthday</label>
          <div className="prow">
            <input
              id="p-bday"
              className="ncinput"
              type="date"
              value={meta.birthday ?? ""}
              onChange={(e) => setMeta(contact.id, { birthday: e.target.value || undefined })}
            />
            {bday && <span className="nchint">{bday}</span>}
          </div>

          <div className="nclabel">Tags</div>
          <div className="chips">
            {(meta.tags ?? []).map((t) => (
              <span key={t} className="chip tagchip">
                {t}
                <button aria-label={`Remove tag ${t}`} onClick={() => removeTag(contact.id, t)}>✕</button>
              </span>
            ))}
          </div>
          <form className="prow" onSubmit={(e) => { e.preventDefault(); submitTag(); }}>
            <input className="ncinput" value={tag} placeholder="Add a tag, e.g. book club" onChange={(e) => setTag(e.target.value)} />
            <button type="submit" className="chip" disabled={!tag.trim()}>Add</button>
          </form>

          <label className="nclabel" htmlFor="p-notes">Notes</label>
          <textarea
            id="p-notes"
            className="ncinput ncmsg"
            rows={4}
            placeholder="Anything you'd like to remember"
            value={meta.notes ?? ""}
            onChange={(e) => setMeta(contact.id, { notes: e.target.value })}
          />
        </div>
      </div>
    </div>,
    root,
  );
}
