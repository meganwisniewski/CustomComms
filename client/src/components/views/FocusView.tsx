import { useEffect, useMemo, useState } from "react";
import { useStore } from "../../store/useStore";
import { lastLine } from "../../lib/format";
import { needsTurn } from "../../lib/turn";
import { hub } from "../../lib/hub";
import { Avatar } from "../Avatar";
import { QuickChips } from "../QuickChips";
import { isSetAside } from "../../lib/setaside";
import { useNow } from "../../lib/useNow";

function suggestError(e: unknown): string {
  const m = String(e instanceof Error ? e.message : e);
  if (m.includes("HTTP 503"))
    return "Suggested replies aren't set up yet — add an Anthropic API key to the hub.";
  if (m.includes("HTTP 502"))
    return "Couldn't reach the draft service — check the hub's API key, then try again.";
  return "Couldn't draft a reply — try again.";
}

export function FocusView() {
  const open = useStore((s) => s.openContact);
  const openWithDraft = useStore((s) => s.openWithDraft);
  const contacts = useStore((s) => s.contacts);
  const handledTurn = useStore((s) => s.handledTurn);
  const markHandled = useStore((s) => s.markHandled);
  const snoozed = useStore((s) => s.snoozed);
  const archived = useStore((s) => s.archived);
  const now = useNow();
  const list = useMemo(
    () => contacts.filter((c) => needsTurn(c, handledTurn) && !isSetAside(c, snoozed, archived, now)),
    [contacts, handledTurn, snoozed, archived, now],
  );
  const [idx, setIdx] = useState(0);
  const current = idx < list.length ? list[idx] : null;

  const [suggesting, setSuggesting] = useState(false);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [sugErr, setSugErr] = useState<string | null>(null);
  const [steer, setSteer] = useState("");

  // Reset drafts whenever the focused card changes.
  useEffect(() => {
    setSuggestions([]);
    setSugErr(null);
    setSuggesting(false);
    setSteer("");
  }, [current?.id]);

  const draftReply = async () => {
    if (!current) return;
    setSuggesting(true);
    setSugErr(null);
    try {
      const r = await hub.suggest(current.id, steer);
      setSuggestions(r.suggestions ?? []);
      if (!r.suggestions?.length) setSugErr("No suggestion came back — try again.");
    } catch (e) {
      setSugErr(suggestError(e));
    } finally {
      setSuggesting(false);
    }
  };

  const sub = (
    <div className="subcap">One at a time — no list, no scrolling. Reply, or set it down for later.</div>
  );

  if (!current) {
    return (
      <>
        {sub}
        <div className="focus">
          <div className="fdone">
            <div className="big">🌿</div>
            <h3>You're all caught up</h3>
            <p style={{ marginTop: 6, fontSize: 13 }}>Nothing waiting. Come back whenever.</p>
          </div>
        </div>
      </>
    );
  }

  const c = current;
  const ll = lastLine(c);
  const lastText = c.thread.length ? c.thread[c.thread.length - 1].text : c.snippet;
  return (
    <>
      {sub}
      <div className="focus">
        <div className="fcnt">
          {idx + 1} OF {list.length}
        </div>
        <div className="fcard">
          <Avatar contact={c} />
          <div className="fn">{c.name}</div>
          <div className="fm">"{lastText}"</div>
          <div className="fl">
            {ll.arrow} {ll.text} · {ll.t}
          </div>
        </div>

        <div className="sugctl">
          <input
            className="sugsteer"
            placeholder="Optional — tell it what to say…"
            value={steer}
            onChange={(e) => setSteer(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                draftReply();
              }
            }}
          />
          <button className="sugbtn" onClick={draftReply} disabled={suggesting}>
            {suggesting ? "…" : suggestions.length ? "↻" : "✨ Suggest"}
          </button>
        </div>
        {suggestions.length > 0 && (
          <div className="sugbox">
            <div className="sughd">
              {steer.trim() ? "Shaped to your note" : "In your voice"} · tap to edit &amp; send
            </div>
            {suggestions.map((s, i) => (
              <button key={i} className="sugopt" onClick={() => openWithDraft(c.id, s)}>
                {s}
              </button>
            ))}
          </div>
        )}
        {sugErr && <div className="sugerr">{sugErr}</div>}

        <div className="facts">
          <button className="pri" onClick={() => open(c.id)}>
            Reply
          </button>
          <button title="Skip for now — it stays in the list" onClick={() => setIdx((i) => i + 1)}>
            Skip
          </button>
          <button title="No reply needed — clear it" onClick={() => markHandled(c.id)}>
            Done
          </button>
        </div>
        <QuickChips contact={c} />
        <div className="fhint">one decision, then the next.</div>
      </div>
    </>
  );
}
