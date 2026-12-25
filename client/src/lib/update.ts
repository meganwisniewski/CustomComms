/** Keep an installed (home-screen) app on the latest build.
 *  iPhone resumes web apps from memory without reloading, so a phone can run
 *  an old build for days. When the app comes back to the foreground, compare
 *  the bundle the hub serves now with the one we're running; reload if newer. */

/** The hashed bundle path referenced by an index.html, e.g. "/assets/index-AbC123.js". */
export function bundleFrom(html: string): string | null {
  const m = html.match(/\/assets\/index-[\w-]+\.js/);
  return m ? m[0] : null;
}

/** The bundle this page is running. */
export function runningBundle(doc: Document = document): string | null {
  const s = doc.querySelector<HTMLScriptElement>('script[type="module"][src*="/assets/index-"]');
  return s ? new URL(s.src, location.href).pathname : null;
}

export async function checkForUpdate(): Promise<boolean> {
  const mine = runningBundle();
  if (!mine) return false; // dev server: nothing to compare
  try {
    const r = await fetch("/", { cache: "no-store", credentials: "include", headers: { accept: "text/html" } });
    if (!r.ok) return false;
    const latest = bundleFrom(await r.text());
    if (latest && latest !== mine) {
      location.reload();
      return true;
    }
  } catch {
    /* offline or hub restarting: try again next time */
  }
  return false;
}

/** Check on returning to the app, and every 15 minutes while open. */
export function watchForUpdates(): () => void {
  const onVis = () => { if (document.visibilityState === "visible") void checkForUpdate(); };
  document.addEventListener("visibilitychange", onVis);
  const iv = setInterval(() => { if (document.visibilityState === "visible") void checkForUpdate(); }, 15 * 60_000);
  return () => { document.removeEventListener("visibilitychange", onVis); clearInterval(iv); };
}
