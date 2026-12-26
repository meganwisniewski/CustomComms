"""Encryption at rest for the hub's SQLite database (SQLCipher).

Off unless HUB_DB_KEY is set (64 hex characters = a raw 256-bit key, kept in
the Pi's .env, apart from the database). With a key:
  * the database is opened through SQLCipher (AES-256, authenticated pages);
  * an existing unencrypted database is converted on startup: a checkpointed
    copy is exported into an encrypted file, verified, swapped in atomically,
    and the unencrypted file and its -wal/-shm journals are removed;
  * backups export a plain copy (scripts/backup.sh then encrypts it with the
    owner's age key), so restoring never depends on this key, and a restored
    plain database is re-encrypted on the next start.
Without a key everything uses the standard library sqlite3, unchanged.

Caveat: flash storage can keep old blocks of the replaced unencrypted file
until they're overwritten; the encryption protects everything written from
now on.
"""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from types import ModuleType

_HEADER = b"SQLite format 3\x00"


def key_hex() -> str | None:
    k = (os.getenv("HUB_DB_KEY") or "").strip().lower()
    if not k:
        return None
    if not re.fullmatch(r"[0-9a-f]{64}", k):
        raise RuntimeError("HUB_DB_KEY must be 64 hex characters (openssl rand -hex 32)")
    return k


def driver() -> ModuleType:
    """sqlcipher3's dbapi2 when a key is set, else the stdlib sqlite3."""
    if key_hex():
        from sqlcipher3 import dbapi2  # type: ignore[import-not-found]
        return dbapi2
    return sqlite3


def _keyed(conn, key: str) -> None:
    conn.execute(f"PRAGMA key = \"x'{key}'\"")
    conn.execute("SELECT count(*) FROM sqlite_master").fetchone()  # raises on a wrong key


def connect(path: str):
    """Open the database (decrypting with HUB_DB_KEY if set)."""
    mod = driver()
    conn = mod.connect(path, check_same_thread=False)
    key = key_hex()
    if key:
        _keyed(conn, key)
    conn.row_factory = mod.Row
    return conn


def is_plaintext(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(16) == _HEADER
    except FileNotFoundError:
        return False


def _remove_journals(path: str) -> None:
    for suffix in ("-wal", "-shm", "-journal"):
        try:
            os.remove(path + suffix)
        except FileNotFoundError:
            pass


def encrypt_in_place(path: str) -> bool:
    """Convert an unencrypted database at `path` to SQLCipher. Returns True if it did."""
    key = key_hex()
    if not key or not is_plaintext(path):
        return False
    from sqlcipher3 import dbapi2 as sc  # type: ignore[import-not-found]

    tmp = path + ".encrypting"
    for p in (tmp, tmp + "-wal", tmp + "-shm"):
        if os.path.exists(p):
            os.remove(p)
    # Fold any WAL contents into the main file first, so the export sees everything.
    plain = sqlite3.connect(path)
    plain.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    before = {t: plain.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
              for (t,) in plain.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    plain.close()

    src = sc.connect(path)
    src.execute(f"ATTACH DATABASE '{tmp}' AS enc KEY \"x'{key}'\"")
    src.execute("SELECT sqlcipher_export('enc')")
    src.execute("DETACH DATABASE enc")
    src.close()

    # Verify the encrypted copy before replacing anything.
    chk = sc.connect(tmp)
    _keyed(chk, key)
    ok = chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    after = {t: chk.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in before}
    chk.close()
    if not ok or after != before:
        os.remove(tmp)
        raise RuntimeError(f"encrypted copy failed verification (ok={ok}, rows {before} -> {after})")
    with open(tmp, "rb") as f:
        os.fsync(f.fileno())
    _remove_journals(path)
    os.replace(tmp, path)          # atomic swap; the plain file's directory entry is gone
    return True


def export_plain(dst: str, src: str | None = None) -> None:
    """Write an unencrypted, consistent copy of the database to `dst` (for backups)."""
    src = src or os.getenv("HUB_DATABASE_PATH", "/data/hub.db")
    if os.path.exists(dst):
        os.remove(dst)
    key = key_hex()
    if key and not is_plaintext(src):
        conn = connect(src)
        conn.execute(f"ATTACH DATABASE '{dst}' AS plain KEY ''")
        conn.execute("SELECT sqlcipher_export('plain')")
        conn.execute("DETACH DATABASE plain")
        conn.close()
    else:
        s, d = sqlite3.connect(src), sqlite3.connect(dst)
        s.backup(d)
        d.close()
        s.close()


if __name__ == "__main__":   # python -m app.dbcrypt export-plain /tmp/out.db
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "export-plain":
        Path(sys.argv[2]).parent.mkdir(parents=True, exist_ok=True)
        export_plain(sys.argv[2])
    else:
        sys.exit("usage: python -m app.dbcrypt export-plain <dst>")
