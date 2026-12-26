import { useEffect, useState } from "react";

/** The current time, refreshed every `everyMs` (and when the app returns to the
 *  foreground), so things that depend on the clock — like a snooze ending —
 *  update on their own. */
export function useNow(everyMs = 30_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const iv = setInterval(tick, everyMs);
    const onVis = () => document.visibilityState === "visible" && tick();
    document.addEventListener("visibilitychange", onVis);
    return () => { clearInterval(iv); document.removeEventListener("visibilitychange", onVis); };
  }, [everyMs]);
  return now;
}
