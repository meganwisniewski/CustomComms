import { useState } from "react";
import { useStore } from "../store/useStore";

export function NewConversation() {
  const composing = useStore((s) => s.composing);
  const setComposing = useStore((s) => s.setComposing);
  const startConversation = useStore((s) => s.startConversation);
  const [to, setTo] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  if (!composing) return null;

  const close = () => {
    setComposing(false);
    setTo("");
    setMsg("");
    setErr(null);
    setBusy(false);
  };

  const start = async () => {
    if (!to.trim() || !msg.trim() || busy) return;
    setBusy(true);
    setErr(null);
    const guid = await startConversation(to, msg);
    setBusy(false);
    if (guid) close();
    else setErr("Couldn't start the chat — check the number/email, or the bridge may be offline.");
  };

  return (
    <>
      <div className="scrim" onClick={close} />
      <div className="newconvo" role="dialog" aria-label="New conversation">
        <div className="nchead">
          <div className="nctitle">New message</div>
          <button className="closex" onClick={close} aria-label="Close">
            ✕
          </button>
        </div>
        <label className="nclabel">To</label>
        <input
          className="ncinput"
          placeholder="Phone number or email"
          value={to}
          onChange={(e) => setTo(e.target.value)}
          autoFocus
        />
        <label className="nclabel">Message</label>
        <textarea
          className="ncinput ncmsg"
          placeholder="Write the first message…"
          value={msg}
          onChange={(e) => setMsg(e.target.value)}
          rows={3}
        />
        {err && <div className="ncerr">{err}</div>}
        <div className="ncactions">
          <button onClick={close}>Cancel</button>
          <button className="pri" onClick={start} disabled={busy || !to.trim() || !msg.trim()}>
            {busy ? "Starting…" : "Start"}
          </button>
        </div>
      </div>
    </>
  );
}
