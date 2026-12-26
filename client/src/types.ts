export type LastWho = "them" | "you" | "group";
export type Lane = "people" | "feed" | "trail";
export type ViewId = "circles" | "board" | "focus" | "lanes";
export type Ring = 1 | 2 | 3;
export type Cadence = "weekly" | "2w" | "monthly" | "fewmonths" | "none";

export interface Message {
  /** BlueBubbles message GUID — needed to tapback or reply to this message. */
  guid?: string;
  from: "me" | "them";
  text: string;
  time: string;
  /** Sender's name (shown on inbound messages in group threads). */
  sender?: string;
  /** Tapback emoji on this message (❤️ 👍 👎 😂 ‼️ ❓). */
  reactions?: string[];
  /** Media/files on this message, as same-origin URLs to render or download. */
  attachments?: { url: string; mime: string; name: string; thumb?: string }[];
  /** iMessage delivery state (on your sent messages, from BlueBubbles). */
  delivered?: boolean;
  read?: boolean;
  /** iMessage bubble/screen effect: Apple id on received messages, or a name on an optimistic send. */
  effect?: string;
  /** Local-only id + state for an optimistic send not yet confirmed by the hub. */
  localId?: string;
  pending?: "sending" | "failed";
}

export interface Contact {
  id: string;
  name: string;
  emoji?: string;
  lane: Lane;
  /** True for a group chat (shows sender names in the thread). */
  isGroup?: boolean;
  closeness: Ring;
  /** days since the last message in the thread */
  age: number;
  /** last message time (ms epoch); used to tie a "handled" mark to that message */
  lastDate?: number | null;
  last: LastWho;
  unread: boolean;
  snippet: string;
  thread: Message[];
}

export interface Group {
  name: string;
  ids: string[];
}

export interface PersonMeta {
  cadence?: Cadence;
  birthday?: string;
  notes?: string;
  /** Free-form user tags, e.g. "work:Deloitte", "Sydney's husband", "book club". */
  tags?: string[];
}

export interface CirclePos {
  c: Ring;
  a: number; // angle in radians
}
