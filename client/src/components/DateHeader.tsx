import { useEffect, useState } from "react";
import { headerDate, msUntilMidnight } from "../lib/date";

/** Today as the frame of the day: "Monday / December 21". Date only, no counts.
 *  Rolls over by itself at midnight. Shown on phones (see .datehead in CSS). */
export function DateHeader() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = setTimeout(() => setNow(new Date()), msUntilMidnight(now));
    return () => clearTimeout(t);
  }, [now]);
  // Also refresh when the app comes back to the foreground (phones pause timers).
  useEffect(() => {
    const onVis = () => document.visibilityState === "visible" && setNow(new Date());
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, []);
  const { weekday, date } = headerDate(now);
  return (
    <div className="datehead">
      <h1>{weekday}</h1>
      <div className="dhdate">{date}</div>
    </div>
  );
}
