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

/** Check whenever the app comes back (visibility, focus, iOS restoring the
 *  page from memory, reconnecting) and every 5 minutes while it's showing. */
export function watchForUpdates(): () => void {
  let last = 0;
  const check = () => {
    if (document.visibilityState !== "visible") return;
    const now = Date.now();
    if (now - last < 2_000) return; // several events fire together on resume
    last = now;
    void checkForUpdate();
  };
  const events: [EventTarget, string][] = [
    [document, "visibilitychange"], [window, "focus"], [window, "pageshow"], [window, "online"],
  ];
  events.forEach(([t, e]) => t.addEventListener(e, check));
  const iv = setInterval(check, 5 * 60_000);
  check();
  return () => { events.forEach(([t, e]) => t.removeEventListener(e, check)); clearInterval(iv); };
}
