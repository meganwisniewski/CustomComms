"""SQLite-backed message store with a delivery-queue lifecycle.

Outbound messages are enqueued (status='queued') and delivered by a background
worker with retries; inbound messages are logged directly (status='received').
SQLite (or SQLCipher when HUB_DB_KEY is set; see dbcrypt), serialized through
a lock — plenty for personal-comms volume.

Each outbound row carries a ``kind`` ('send' | 'react') and optional ``extras``
(a JSON blob) holding rich-send options (reply_to/effect/subject) or the
reaction details, so rich actions ride the same store-and-forward queue.

Status lifecycle for outbound:
    queued  -> sent      (delivered)
    queued  -> queued    (retry scheduled; next_attempt_at in the future)
    queued  -> failed    (permanent error hit max_attempts)
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import dbcrypt

_lock = threading.Lock()
_conn: Any = None   # sqlite3 / sqlcipher3 connection

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    direction       TEXT NOT NULL,            -- 'out' | 'in'
    channel         TEXT NOT NULL,
    peer            TEXT,                      -- recipient (out) or sender (in)
    body            TEXT NOT NULL,
    title           TEXT,
    status          TEXT NOT NULL,            -- queued | sent | failed | received
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT,                      -- ISO ts; when the worker may next try
    provider_id     TEXT,
    error           TEXT,
    kind            TEXT NOT NULL DEFAULT 'send',  -- 'send' | 'react'
    extras          TEXT,                          -- JSON: rich-send / reaction options
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_due
    ON messages(status, next_attempt_at);

CREATE TABLE IF NOT EXISTS people (
    id           TEXT PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT '',
    doc          TEXT NOT NULL,            -- full JSON Person record (source of truth)
    source       TEXT NOT NULL DEFAULT 'manual',
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL              -- JSON blob
);
"""

# Columns added after the original schema shipped; applied to existing DBs on init.
_MIGRATIONS = [
    ("kind", "ALTER TABLE messages ADD COLUMN kind TEXT NOT NULL DEFAULT 'send'"),
    ("extras", "ALTER TABLE messages ADD COLUMN extras TEXT"),
]


def init(db_path: str) -> None:
    global _conn
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    # With HUB_DB_KEY set, convert an unencrypted database once, then open it encrypted.
    dbcrypt.encrypt_in_place(db_path)
    _conn = dbcrypt.connect(db_path)
    with _lock:
        _conn.executescript(_SCHEMA)
        _migrate()
        _conn.commit()


def _migrate() -> None:
    """Add columns missing from an older database (idempotent)."""
    existing = {r["name"] for r in _c().execute("PRAGMA table_info(messages)").fetchall()}
    for col, ddl in _MIGRATIONS:
        if col not in existing:
            _c().execute(ddl)


def _c() -> Any:
    if _conn is None:
        raise RuntimeError("db.init() must be called before use")
    return _conn


def get_setting(key: str, default: Any = None) -> Any:
    """Read a JSON setting value (or default if unset)."""
    with _lock:
        row = _c().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return default
    try:
        return json.loads(row["value"])
    except (ValueError, TypeError):
        return default


def set_setting(key: str, value: Any) -> None:
    with _lock:
        _c().execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
        _c().commit()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


# --- writes -----------------------------------------------------------------

def enqueue(*, channel: str, peer: str | None, body: str, title: str | None = None,
            kind: str = "send", extras: dict[str, Any] | None = None) -> int:
    """Add an outbound message (or reaction) to the queue, due immediately."""
    now = _iso(_now())
    extras_json = json.dumps(extras) if extras else None
    with _lock:
        cur = _c().execute(
            """
            INSERT INTO messages
                (direction, channel, peer, body, title, status, attempts,
                 next_attempt_at, kind, extras, created_at, updated_at)
            VALUES ('out', ?, ?, ?, ?, 'queued', 0, ?, ?, ?, ?, ?)
            """,
            (channel, peer, body, title, now, kind, extras_json, now, now),
        )
        _c().commit()
        return int(cur.lastrowid)


def log_inbound(*, channel: str, peer: str | None, body: str,
                provider_id: str | None = None) -> int:
    now = _iso(_now())
    with _lock:
        cur = _c().execute(
            """
            INSERT INTO messages
                (direction, channel, peer, body, status, attempts,
                 provider_id, created_at, updated_at)
            VALUES ('in', ?, ?, ?, 'received', 0, ?, ?, ?)
            """,
            (channel, peer, body, provider_id, now, now),
        )
        _c().commit()
        return int(cur.lastrowid)


def claim_due(limit: int = 20) -> list[dict[str, Any]]:
    """Return queued outbound messages whose next_attempt_at is due."""
    now = _iso(_now())
    with _lock:
        rows = _c().execute(
            """
            SELECT * FROM messages
            WHERE direction='out' AND status='queued'
              AND (next_attempt_at IS NULL OR next_attempt_at <= ?)
            ORDER BY id ASC LIMIT ?
            """,
            (now, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def mark_sent(msg_id: int, provider_id: str | None) -> None:
    now = _iso(_now())
    with _lock:
        _c().execute(
            """UPDATE messages
               SET status='sent', attempts=attempts+1, provider_id=?,
                   error=NULL, next_attempt_at=NULL, updated_at=?
               WHERE id=?""",
            (provider_id, now, msg_id),
        )
        _c().commit()


def mark_failed(msg_id: int, error: str | None) -> None:
    now = _iso(_now())
    with _lock:
        _c().execute(
            """UPDATE messages
               SET status='failed', attempts=attempts+1, error=?,
                   next_attempt_at=NULL, updated_at=?
               WHERE id=?""",
            (error, now, msg_id),
        )
        _c().commit()


def reschedule(msg_id: int, delay_seconds: float, error: str | None) -> None:
    """Keep the message queued and set the next attempt time."""
    now = _now()
    with _lock:
        _c().execute(
            """UPDATE messages
               SET status='queued', attempts=attempts+1, error=?,
                   next_attempt_at=?, updated_at=?
               WHERE id=?""",
            (error, _iso(now + timedelta(seconds=delay_seconds)), _iso(now), msg_id),
        )
        _c().commit()


# --- reads ------------------------------------------------------------------

def recent(limit: int = 50, status: str | None = None) -> list[dict[str, Any]]:
    with _lock:
        if status:
            rows = _c().execute(
                "SELECT * FROM messages WHERE status=? ORDER BY id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = _c().execute(
                "SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
    return [dict(r) for r in rows]


def get(msg_id: int) -> dict[str, Any] | None:
    with _lock:
        row = _c().execute("SELECT * FROM messages WHERE id=?", (msg_id,)).fetchone()
    return dict(row) if row else None


# --- people (contact records) -----------------------------------------------

def person_upsert(*, id: str, display_name: str, doc: str, source: str,
                  created_at: str, updated_at: str) -> None:
    with _lock:
        _c().execute(
            """
            INSERT INTO people (id, display_name, doc, source, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                display_name = excluded.display_name,
                doc          = excluded.doc,
                source       = excluded.source,
                updated_at   = excluded.updated_at
            """,
            (id, display_name, doc, source, created_at, updated_at),
        )
        _c().commit()


def person_get(id: str) -> dict[str, Any] | None:
    with _lock:
        row = _c().execute("SELECT * FROM people WHERE id=?", (id,)).fetchone()
    return dict(row) if row else None


def person_list() -> list[dict[str, Any]]:
    with _lock:
        rows = _c().execute(
            "SELECT * FROM people ORDER BY display_name COLLATE NOCASE ASC, id ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def person_delete(id: str) -> bool:
    with _lock:
        cur = _c().execute("DELETE FROM people WHERE id=?", (id,))
        _c().commit()
    return cur.rowcount > 0
