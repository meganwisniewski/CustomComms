import { Fragment, useEffect, useRef, useState, type ChangeEvent, type MouseEvent, type ReactNode } from "react";
import { useStore } from "../store/useStore";
import { lastLine } from "../lib/format";
import { htmlToMarkdown, isBlank } from "../lib/richtext";
import { activeOverride, chatNotifies } from "../lib/hub";
import { Avatar } from "./Avatar";
import { QuickChips } from "./QuickChips";
import { PersonSheet } from "./PersonSheet";
import { EFFECTS, effectFor } from "../lib/effects";
import { linkParts } from "../lib/linkify";
import { hub, type LinkPreview } from "../lib/hub";

// The six iMessage tapbacks, in the order iOS shows them.
const REACTIONS: { name: string; emoji: string }[] = [
  { name: "love", emoji: "❤️" },
  { name: "like", emoji: "👍" },
  { name: "dislike", emoji: "👎" },
  { name: "laugh", emoji: "😂" },
  { name: "emphasize", emoji: "‼️" },
  { name: "question", emoji: "❓" },
];

// A compact, curated emoji set for the in-composer picker (covers everyday use;
// the OS emoji keyboard still works too).
const EMOJIS = [
  "😀","😂","🥰","😍","😊","😉","😎","🤔","😅","🙃","😭","😔","😴","🤗","🙄","😳",
  "🥳","😇","🤩","😬","😘","🥹","😩","🫠","❤️","🧡","💛","💚","💙","💜","🖤","🤍",
  "💕","💔","🫶","👍","👎","👏","🙌","🙏","👋","🤝","💪","✌️","🤞","🔥","✨","🎉",
  "💯","⭐","☀️","🌙","🌸","🍀","☕","🍕","🎂","🐶","🐱","📸","💬","✅","❓","❗",
];

/** Message text with tappable http(s) links (rendered as text, never HTML). */
function LinkedText({ text }: { text: string }) {
  return (
    <>
      {linkParts(text).map((p, k) =>
        p.href ? (
          <a key={k} className="msglink" href={p.href} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()}>
            {p.text}
          </a>
        ) : (
          <Fragment key={k}>{p.text}</Fragment>
        ),
      )}
    </>
  );
}

const previewCache = new Map<string, Promise<LinkPreview | null>>();

/** A small card for the first link in a message (title + site), opened in a new tab. */
function LinkCard({ text }: { text: string }) {
  const url = linkParts(text).find((p) => p.href)?.href;
  const [data, setData] = useState<LinkPreview | null>(null);
  useEffect(() => {
    if (!url) return;
    const req = { live: true }; // ignore a late answer after this card is gone
    if (!previewCache.has(url)) previewCache.set(url, hub.linkPreview(url).catch(() => null));
    previewCache.get(url)!.then((d) => { if (req.live) setData(d); });
    return () => { req.live = false; };
  }, [url]);
  if (!url || !data) return null;
  return (
    <a className="lpcard" href={url} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()}>
      <span className="lpsite">{data.site}</span>
      <span className="lptitle">{data.title}</span>
      {data.description && <span className="lpdesc">{data.description}</span>}
    </a>
  );
}

/** Audio/voice message: a player, or a link if this browser can't play the format. */
function AttAudio({ src, name }: { src: string; name: string }) {
  const [failed, setFailed] = useState(false);
  if (failed)
    return (
      <a className="att att-file" href={src} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>
        🎙 {name || "Voice message"} · open
      </a>
    );
  return <audio className="att att-audio" src={src} controls preload="metadata" onClick={(e) => e.stopPropagation()} onError={() => setFailed(true)} />;
}

/** A photo in a bubble: calm placeholder while it loads, a note if it fails. */
function AttImage({ src, alt }: { src: string; alt: string }) {
  const [state, setState] = useState<"loading" | "ok" | "error">("loading");
  return (
    <span className={"attimg " + state}>
      {state !== "ok" && (
        <span className="attnote">{state === "loading" ? "Loading photo…" : "Photo didn’t load · tap to open"}</span>
      )}
      <img
        className="att-img"
        src={src}
        alt={alt}
        loading="lazy"
        onLoad={() => setState("ok")}
        onError={() => setState("error")}
      />
    </span>
  );
}

const isTouch = () =>
  typeof window !== "undefined" && !!window.matchMedia?.("(pointer: coarse)").matches;

export function ConversationPanel() {
  const id = useStore((s) => s.activeContactId);
  const contact = useStore((s) => s.contacts.find((x) => x.id === id));
  const openContact = useStore((s) => s.openContact);
  const loadThread = useStore((s) => s.loadThread);
  const sendMessage = useStore((s) => s.sendMessage);
  const sendAttachment = useStore((s) => s.sendAttachment);
  const retrySend = useStore((s) => s.retrySend);
  const reactTo = useStore((s) => s.reactTo);
  const pendingDraft = useStore((s) => s.pendingDraft);
  const setPendingDraft = useStore((s) => s.setPendingDraft);
  const notifyPrefs = useStore((s) => s.notifyPrefs);
  const toggleChatNotify = useStore((s) => s.toggleChatNotify);
  const setTempOverride = useStore((s) => s.setTempOverride);
  const clearOverride = useStore((s) => s.clearOverride);
  const close = () => openContact(null);

  // Which bubble's tapback/reply menu is open (by message guid).
  const [menuFor, setMenuFor] = useState<string | null>(null);
  // The message we're replying to, if any.
  const [replyTo, setReplyTo] = useState<{ guid: string; text: string } | null>(null);
  // Composer empty? (drives placeholder + send-button enablement)
  const [empty, setEmpty] = useState(true);
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [effectOpen, setEffectOpen] = useState(false);
  const [aboutOpen, setAboutOpen] = useState(false);
  const [effect, setEffect] = useState<string | null>(null);
  const [revealed, setRevealed] = useState<Set<string>>(new Set());
  const [bellOpen, setBellOpen] = useState(false);
  const threadRef = useRef<HTMLDivElement>(null);
  const editorRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const onPickFiles = (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    files.forEach((f) => sendAttachment(id!, f));
    e.target.value = ""; // allow re-picking the same file
  };

  const clearEditor = () => {
    if (editorRef.current) editorRef.current.innerHTML = "";
    setEmpty(true);
  };

  // Load the real thread on open, then poll for new messages while it's open.
  useEffect(() => {
    if (!id) return;
    clearEditor();
    setMenuFor(null);
    setReplyTo(null);
    setEmojiOpen(false);
    setBellOpen(false);
    // If opened with a suggested reply, prefill the composer with it (once).
    if (pendingDraft && editorRef.current) {
      editorRef.current.innerText = pendingDraft;
      setEmpty(false);
      setPendingDraft(null);
    }
    loadThread(id);
    const iv = setInterval(() => loadThread(id), 5000);
    return () => clearInterval(iv);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  // Read receipts: mark the chat read when it opens, and again whenever a new
  // message from them arrives while it's open.
  const lastInbound = useStore(
    (s) => s.contacts.find((x) => x.id === id)?.thread.filter((m) => m.from === "them" && m.guid).at(-1)?.guid,
  );
  useEffect(() => {
    if (id && lastInbound) hub.markRead(id).catch(() => {}); // once their messages are loaded
  }, [id, lastInbound]);

  // Their typing bubble: checked every 3 s while the chat is open.
  const [theyTyping, setTheyTyping] = useState(false);
  useEffect(() => {
    if (!id) return;
    const req = { live: true };
    const poll = () => hub.typing(id).then((r) => req.live && setTheyTyping(r.typing)).catch(() => {});
    poll();
    const iv = setInterval(poll, 3000);
    return () => { req.live = false; clearInterval(iv); setTheyTyping(false); };
  }, [id]);

  // Your typing bubble: on while you type, off after 5 s idle, on send, or on close.
  const typingRef = useRef<{ on: boolean; timer?: ReturnType<typeof setTimeout> }>({ on: false });
  const stopTyping = () => {
    const t = typingRef.current;
    if (t.timer) clearTimeout(t.timer);
    if (t.on && id) hub.setTyping(id, false).catch(() => {});
    t.on = false;
  };
  const noteTyping = () => {
    const t = typingRef.current;
    if (!id) return;
    if (!t.on) { t.on = true; hub.setTyping(id, true).catch(() => {}); }
    if (t.timer) clearTimeout(t.timer);
    t.timer = setTimeout(stopTyping, 5000);
  };
  // Closing or switching chats clears the bubble in the chat being left.
  useEffect(() => {
    const chat = id;
    const t = typingRef.current;
    return () => {
      if (t.timer) clearTimeout(t.timer);
      if (t.on && chat) hub.setTyping(chat, false).catch(() => {});
      t.on = false;
    };
  }, [id]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (bellOpen) setBellOpen(false);
        else if (menuFor) setMenuFor(null);
        else if (replyTo) setReplyTo(null);
        else close();
      }
    };
    if (id) document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, menuFor, replyTo, bellOpen]);

  const msgs = contact?.thread ?? [];
  useEffect(() => {
    const el = threadRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [id, msgs.length]);

  if (!id || !contact) return null;
  const c = contact;
  const ll = lastLine(c);
  const notifies = chatNotifies(c.id, notifyPrefs);

  const send = () => {
    const el = editorRef.current;
    if (!el || isBlank(el.innerHTML)) return;
    const plain = el.innerText.trim(); // what iMessage delivers
    if (!plain) return;
    const rich = htmlToMarkdown(el.innerHTML); // Markdown, for channels that carry it
    stopTyping();
    sendMessage(c.id, plain, replyTo?.guid, rich, effect ?? undefined);
    clearEditor();
    setReplyTo(null);
    setEmojiOpen(false);
    setEffectOpen(false);
    setEffect(null);
  };

  // Insert an emoji at the caret (editor keeps focus via mousedown preventDefault).
  const insertEmoji = (emo: string) => {
    const el = editorRef.current;
    if (!el) return;
    el.focus();
    document.execCommand("insertText", false, emo);
    setEmpty(isBlank(el.innerHTML));
  };

  // Apply an inline format to the current selection. styleWithCSS=false makes
  // execCommand emit tags (<b>, <i>, …) rather than inline styles, which our
  // Markdown serializer expects.
  const fmt = (cmd: string) => {
    const el = editorRef.current;
    if (!el) return;
    el.focus();
    try {
      document.execCommand("styleWithCSS", false, "false");
    } catch {
      /* not all browsers expose styleWithCSS; tags are still the default */
    }
    document.execCommand(cmd);
    setEmpty(isBlank(el.innerHTML));
  };

  const tapback = (guid: string, reaction: string) => {
    reactTo(c.id, guid, reaction);
    setMenuFor(null);
  };

  const startReply = (guid: string, text: string) => {
    setReplyTo({ guid, text });
    setMenuFor(null);
    editorRef.current?.focus();
  };

  const FORMATS: { cmd: string; label: string; title: string }[] = [
    { cmd: "bold", label: "B", title: "Bold (⌘B)" },
    { cmd: "italic", label: "I", title: "Italic (⌘I)" },
    { cmd: "underline", label: "U", title: "Underline (⌘U)" },
    { cmd: "strikeThrough", label: "S", title: "Strikethrough" },
  ];

  return (
    <>
      <div className="scrim" onClick={close} />
      <aside className="panel" role="dialog" aria-label={`Conversation with ${c.name}`}>
        <div className="phead">
          <button className="pwho" onClick={() => setAboutOpen(true)} aria-label={`About ${c.name}`} title="Details, notes and tags">
            <Avatar contact={c} />
            <span>
              <span className="pname">{c.name}</span>
              <span className="psub">
                {ll.arrow} {ll.text} · {ll.t}
              </span>
            </span>
          </button>
          <div className="pheadbtns">
            <div className="bellwrap">
              <button
                className="closex"
                onClick={() => setBellOpen((o) => !o)}
                aria-label="Notification options for this chat"
                title={notifies ? "Notifying — options" : "Not notifying — options"}
              >
                {notifies ? "🔔" : "🔕"}
              </button>
              {bellOpen && (
                <div className="bellmenu">
                  {(() => {
                    const flip = notifies ? "mute" : "notify";
                    const verb = notifies ? "Mute" : "Notify";
                    const nextTomorrow = () => {
                      const d = new Date();
                      d.setDate(d.getDate() + 1);
                      d.setHours(9, 0, 0, 0);
                      return d.getTime();
                    };
                    const durations: [string, number][] = [
                      ["for 1 hour", Date.now() + 3600_000],
                      ["for 8 hours", Date.now() + 8 * 3600_000],
                      ["until tomorrow", nextTomorrow()],
                    ];
                    const ov = activeOverride(c.id, notifyPrefs);
                    const pick = (until: number) => {
                      setTempOverride(c.id, flip as "notify" | "mute", until);
                      setBellOpen(false);
                    };
                    return (
                      <>
                        {durations.map(([lbl, until]) => (
                          <button key={lbl} onClick={() => pick(until)}>
                            {verb} {lbl}
                          </button>
                        ))}
                        <div className="belldiv" />
                        <button onClick={() => { toggleChatNotify(c.id); setBellOpen(false); }}>
                          {verb} from now on
                        </button>
                        {ov && (
                          <button onClick={() => { clearOverride(c.id); setBellOpen(false); }}>
                            Clear timed setting
                          </button>
                        )}
                      </>
                    );
                  })()}
                </div>
              )}
            </div>
            <button className="closex" onClick={close} aria-label="Close">
              ✕
            </button>
          </div>
        </div>
        <div className="pchips"><QuickChips contact={c} onDone={close} /></div>
        {aboutOpen && <PersonSheet contact={c} onClose={() => setAboutOpen(false)} />}
        <div className="thread" ref={threadRef}>
          {c.age > 14 && <div className="daydiv">last message {ll.t} ago</div>}
          {(() => {
            // index of the last outgoing message — only it shows a Delivered/Read line
            let lastMine = -1;
            msgs.forEach((m, i) => { if (m.from === "me") lastMine = i; });
            return msgs.map((m, i) => {
            const showDiv = i === 0 || msgs[i - 1].time !== m.time;
            const side = m.from === "me" ? "me" : "them";
            const canAct = !!m.guid; // optimistic / un-synced bubbles have no guid yet
            // status line under an outgoing message
            let status: ReactNode = null;
            if (m.from === "me") {
              if (m.pending === "sending") status = <div className="msgstat">Sending…</div>;
              else if (m.pending === "failed")
                status = (
                  <div className="msgstat err">
                    Not sent ·{" "}
                    <button onClick={() => m.localId && retrySend(c.id, m.localId)}>Retry</button>
                  </div>
                );
              else if (i === lastMine && (m.read || m.delivered))
                status = <div className="msgstat">{m.read ? "Read" : "Delivered"}</div>;
            }
            return (
              <Fragment key={i}>
                {showDiv && m.time && <div className="daydiv">{m.time}</div>}
                {c.isGroup && m.from === "them" && m.sender &&
                  (i === 0 || msgs[i - 1].from !== "them" || msgs[i - 1].sender !== m.sender) && (
                    <div className="sender">{m.sender}</div>
                  )}
                <div
                  className={"bub " + side + (canAct ? " actionable" : "")}
                  onClick={() => canAct && setMenuFor((g) => (g === m.guid ? null : m.guid!))}
                  title={canAct ? "Tap to react or reply" : undefined}
                >
                  {effectFor(m.effect)?.name === "invisible-ink" && !revealed.has(m.guid ?? m.localId ?? String(i)) ? (
                    <span
                      className="inkhide"
                      role="button"
                      tabIndex={0}
                      aria-label="Invisible ink — tap to reveal"
                      onClick={(e) => {
                        e.stopPropagation();
                        setRevealed((r) => new Set(r).add(m.guid ?? m.localId ?? String(i)));
                      }}
                    >
                      {m.text}
                    </span>
                  ) : (
                    <LinkedText text={m.text} />
                  )}
                  {m.text.includes("http") && <LinkCard text={m.text} />}
                  {m.attachments?.map((a, j) => {
                    const stop = (e: MouseEvent) => e.stopPropagation(); // don't toggle the tapback menu
                    if (a.mime.startsWith("image/"))
                      return (
                        <a key={j} className="att" href={a.url} target="_blank" rel="noreferrer" onClick={stop}>
                          <AttImage src={a.thumb ?? a.url} alt={a.name || "image"} />
                        </a>
                      );
                    if (a.mime.startsWith("audio/") || /\.(caf|m4a|mp3|amr|aac|wav)$/i.test(a.name))
                      return <AttAudio key={j} src={a.url} name={a.name} />;
                    if (a.mime.startsWith("video/"))
                      return <video key={j} className="att att-vid" src={a.url} controls preload="metadata" onClick={stop} />;
                    return (
                      <a key={j} className="att att-file" href={a.url} target="_blank" rel="noreferrer" onClick={stop}>
                        📎 {a.name || "File"}
                      </a>
                    );
                  })}
                  {m.reactions?.length ? <span className="tapbacks">{m.reactions.join("")}</span> : null}
                </div>
                {effectFor(m.effect) && (
                  <div className={"fxnote " + side}>
                    sent with {effectFor(m.effect)!.label} {effectFor(m.effect)!.emoji}
                  </div>
                )}
                {menuFor === m.guid && canAct && (
                  <div className={"msgactions " + side}>
                    {REACTIONS.map((r) => (
                      <button key={r.name} title={r.name} onClick={() => tapback(m.guid!, r.name)}>
                        {r.emoji}
                      </button>
                    ))}
                    <button className="reply" onClick={() => startReply(m.guid!, m.text)}>
                      ↩ Reply
                    </button>
                  </div>
                )}
                {status}
              </Fragment>
            );
            });
          })()}
          {theyTyping && (
            <div className="bub them typingbub" aria-label={`${c.name} is typing`}>
              <span /><span /><span />
            </div>
          )}
        </div>
        <div className="composer">
          {emojiOpen && (
            <div className="emojipanel" role="listbox" aria-label="Emoji">
              {EMOJIS.map((e) => (
                <button
                  key={e}
                  type="button"
                  // keep the editor's focus/caret so insertText lands in place
                  onMouseDown={(ev) => ev.preventDefault()}
                  onClick={() => insertEmoji(e)}
                >
                  {e}
                </button>
              ))}
            </div>
          )}
          {effectOpen && (
            <div className="effectpanel" role="dialog" aria-label="Send with an effect">
              {(["bubble", "screen"] as const).map((kind) => (
                <div key={kind} className="fxgroup">
                  <div className="fxhead">{kind === "bubble" ? "Bubble" : "Screen"}</div>
                  <div className="chips">
                    {EFFECTS.filter((e) => e.kind === kind).map((e) => (
                      <button
                        key={e.name}
                        type="button"
                        className="chip"
                        aria-pressed={effect === e.name}
                        onMouseDown={(ev) => ev.preventDefault()}
                        onClick={() => { setEffect(e.name); setEffectOpen(false); }}
                      >
                        {e.emoji} {e.label}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
          {effect && (
            <div className="replyctx effectpill">
              <span className="rlabel">Sending with</span>
              <span className="rtext">{effectFor(effect)?.label} {effectFor(effect)?.emoji}</span>
              <button onClick={() => setEffect(null)} aria-label="Send without an effect">
                ✕
              </button>
            </div>
          )}
          {replyTo && (
            <div className="replyctx">
              <span className="rlabel">↩ Replying to</span>
              <span className="rtext">{replyTo.text || "(attachment)"}</span>
              <button onClick={() => setReplyTo(null)} aria-label="Cancel reply">
                ✕
              </button>
            </div>
          )}
          <div className="fmtbar" role="toolbar" aria-label="Text formatting">
            {FORMATS.map((f) => (
              <button
                key={f.cmd}
                type="button"
                className={"fmt f-" + f.cmd}
                title={f.title}
                aria-label={f.title}
                // mousedown would blur the editor and drop the selection; prevent it
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => fmt(f.cmd)}
              >
                {f.label}
              </button>
            ))}
            <button
              type="button"
              className={"fmt emoji" + (emojiOpen ? " on" : "")}
              title="Emoji"
              aria-label="Emoji"
              aria-pressed={emojiOpen}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => setEmojiOpen((o) => !o)}
            >
              😊
            </button>
            <button
              type="button"
              className={"fmt effectbtn" + (effectOpen || effect ? " on" : "")}
              title="Send with an effect"
              aria-label="Send with an effect"
              aria-pressed={effectOpen}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => { setEffectOpen((o) => !o); setEmojiOpen(false); }}
            >
              ✨
            </button>
            {/* A <label> wrapping the input opens the picker natively. iPhone (esp. a
                home-screen app) can ignore a script-triggered click on a hidden input. */}
            <label
              className="fmt attach"
              title="Attach a photo, video, or file"
              aria-label="Attach a photo, video, or file"
              onMouseDown={(e) => e.preventDefault()}
            >
              📎
              <input ref={fileRef} className="visually-hidden" type="file" multiple onChange={onPickFiles} />
            </label>
          </div>
          <div className="inputrow">
            <div
              ref={editorRef}
              className={"editor rich" + (empty ? " empty" : "")}
              contentEditable
              role="textbox"
              aria-multiline="true"
              aria-label="Message"
              data-ph={replyTo ? "Reply…" : "Message…"}
              suppressContentEditableWarning
              onInput={() => {
                const blank = isBlank(editorRef.current?.innerHTML ?? "");
                setEmpty(blank);
                if (blank) stopTyping(); else noteTyping();
              }}
              onKeyDown={(e) => {
                // Keyboard Enter sends (Shift+Enter = new line). On touch screens
                // Enter is a new line; the ↑ button sends.
                if (e.key === "Enter" && !e.shiftKey && !isTouch()) {
                  e.preventDefault();
                  send();
                }
              }}
            />
            <button className="send" onClick={send} aria-label="Send" disabled={empty}>
              ↑
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}
