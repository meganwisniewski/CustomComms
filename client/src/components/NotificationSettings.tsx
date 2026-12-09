import { useStore } from "../store/useStore";

export function NotificationSettings() {
  const open = useStore((s) => s.notifOpen);
  const setOpen = useStore((s) => s.setNotifOpen);
  const prefs = useStore((s) => s.notifyPrefs);
  const save = useStore((s) => s.saveNotifyPrefs);
  if (!open) return null;

  const enabled = prefs?.enabled ?? true;
  const hoursMode = prefs?.hours_mode ?? "always";
  const peopleMode = prefs?.people_mode ?? "all";
  const as = prefs?.active_start ?? "";
  const ae = prefs?.active_end ?? "";
  const allowedCount = prefs?.allowed?.length ?? 0;
  const mutedCount = prefs?.muted?.length ?? 0;
  const close = () => setOpen(false);

  return (
    <>
      <div className="scrim" onClick={close} />
      <div className="newconvo" role="dialog" aria-label="Notification settings">
        <div className="nchead">
          <div className="nctitle">Notifications</div>
          <button className="closex" onClick={close} aria-label="Close">
            ✕
          </button>
        </div>

        <label className="ncrow">
          <span>Push notifications</span>
          <input type="checkbox" checked={enabled} onChange={(e) => save({ enabled: e.target.checked })} />
        </label>

        {/* WHEN */}
        <div className="nclabel">When</div>
        <select className="ncinput" value={hoursMode} disabled={!enabled}
          onChange={(e) => save({ hours_mode: e.target.value as "always" | "window" })}>
          <option value="always">Any time</option>
          <option value="window">Only during these hours</option>
        </select>
        {hoursMode === "window" && (
          <div className="ncquiet">
            <span className="nclabel">From</span>
            <input className="ncinput" type="time" value={as} disabled={!enabled}
              onChange={(e) => save({ active_start: e.target.value || null })} />
            <span className="nclabel">To</span>
            <input className="ncinput" type="time" value={ae} disabled={!enabled}
              onChange={(e) => save({ active_end: e.target.value || null })} />
          </div>
        )}

        {/* WHO */}
        <div className="nclabel">Who</div>
        <select className="ncinput" value={peopleMode} disabled={!enabled}
          onChange={(e) => save({ people_mode: e.target.value as "all" | "selected" })}>
          <option value="all">Everyone (except muted)</option>
          <option value="selected">Only people I choose</option>
        </select>
        <div className="nchint">
          {peopleMode === "selected"
            ? `Open a chat and tap 🔔 to add it. ${allowedCount} chosen.`
            : `Open a chat and tap 🔔 to mute it. ${mutedCount} muted.`}
        </div>

        <div className="ncactions">
          <button className="pri" onClick={close}>Done</button>
        </div>
      </div>
    </>
  );
}
