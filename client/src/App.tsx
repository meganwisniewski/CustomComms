import { useEffect } from "react";
import type { FC } from "react";
import { useStore } from "./store/useStore";
import { TopBar } from "./components/TopBar";
import { ViewSwitcher } from "./components/ViewSwitcher";
import { CirclesView } from "./components/views/CirclesView";
import { BoardView } from "./components/views/BoardView";
import { FocusView } from "./components/views/FocusView";
import { LanesView } from "./components/views/LanesView";
import { ConversationPanel } from "./components/ConversationPanel";
import { NewConversation } from "./components/NewConversation";
import { NotificationSettings } from "./components/NotificationSettings";
import type { ViewId } from "./types";
import { watchForUpdates } from "./lib/update";
import { startUiSync } from "./lib/uisync";

const VIEWS: Record<ViewId, FC> = {
  circles: CirclesView,
  board: BoardView,
  focus: FocusView,
  lanes: LanesView,
};

export function App() {
  const theme = useStore((s) => s.theme);
  const calm = useStore((s) => s.calm);
  const view = useStore((s) => s.view);
  const loadData = useStore((s) => s.loadData);
  const loadHealth = useStore((s) => s.loadHealth);
  const loadNotifyPrefs = useStore((s) => s.loadNotifyPrefs);
  const bridgeOk = useStore((s) => s.bridgeOk);
  const status = useStore((s) => s.status);
  const error = useStore((s) => s.error);
  const setComposing = useStore((s) => s.setComposing);

  useEffect(() => {
    const r = document.documentElement;
    if (theme) r.setAttribute("data-theme", theme);
    else r.removeAttribute("data-theme");
  }, [theme]);

  useEffect(() => {
    document.documentElement.setAttribute("data-calm", calm ? "on" : "off");
  }, [calm]);

  // Load conversations on start, then refresh on a gentle poll.
  useEffect(() => {
    loadData();
    const iv = setInterval(loadData, 12000);
    return () => clearInterval(iv);
  }, [loadData]);

  // Watch the iMessage bridge so we can warn when it's offline.
  useEffect(() => {
    loadHealth();
    const iv = setInterval(loadHealth, 30000);
    return () => clearInterval(iv);
  }, [loadHealth]);

  useEffect(() => {
    loadNotifyPrefs();
  }, [loadNotifyPrefs]);

  // Installed app: pick up new builds when returning to the foreground.
  useEffect(() => watchForUpdates(), []);

  // Circles, board, tags and handled marks: the same on every device.
  useEffect(() => startUiSync(), []);

  const ViewComp = VIEWS[view];

  return (
    <>
      <div className="app">
        <TopBar />
        {bridgeOk === false && (
          <div className="bridgebanner">
            iMessage bridge is offline — messages you send will go out when it reconnects.
          </div>
        )}
        <ViewSwitcher />
        <div className="view">
          <ViewComp />
        </div>
        <p className="foot">
          {status === "loading" && "Connecting to your hub…"}
          {status === "error" && `Can't reach the hub — ${error}`}
          {status === "ready" && (
            <span className="live">
              <b>Live.</b> Connected to your hub.
            </span>
          )}
          {status === "idle" && "Starting…"}
        </p>
        {/* Phones: compose button within thumb reach, beside the bottom view bar. */}
        <button className="fab" onClick={() => setComposing(true)} aria-label="New conversation" title="New conversation">
          +
        </button>
      </div>
      <div className="overlay-root">
        <ConversationPanel />
        <NewConversation />
        <NotificationSettings />
      </div>
    </>
  );
}
