import { useStore } from "../store/useStore";
import { DateHeader } from "./DateHeader";

// null = Synthwave (the default theme).
const THEME_META = {
  synth: { glyph: "✦", title: "Theme: Synthwave — click for Light" },
  light: { glyph: "☀", title: "Theme: Light — click for Dark" },
  dark: { glyph: "☾", title: "Theme: Dark — click for Synthwave" },
} as const;

export function TopBar() {
  const calm = useStore((s) => s.calm);
  const toggleCalm = useStore((s) => s.toggleCalm);
  const toggleTheme = useStore((s) => s.toggleTheme);
  const theme = useStore((s) => s.theme);
  const setComposing = useStore((s) => s.setComposing);
  const setNotifOpen = useStore((s) => s.setNotifOpen);
  const tm = THEME_META[theme ?? "synth"];
  return (
    <div className="topbar">
      <div className="brand">
        <h1>
          CustomComms<span className="dot">.</span>
        </h1>
      </div>
      <DateHeader />
      <div className="controls">
        <button className="btn newbtn" onClick={() => setComposing(true)} title="Start a new conversation">
          ✎ New
        </button>
        <button className="btn iconbtn" onClick={() => setNotifOpen(true)} aria-label="Notification settings" title="Notification settings">
          🔔
        </button>
        <button className="btn calmbtn" aria-pressed={calm} onClick={toggleCalm} title="Lower visual stimulation" aria-label="Calm mode">
          ◐<span className="lbl"> Calm</span>
        </button>
        <button className="btn iconbtn" onClick={toggleTheme} aria-label={tm.title} title={tm.title}>
          {tm.glyph}
        </button>
      </div>
    </div>
  );
}
