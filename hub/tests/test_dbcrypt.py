"""Encryption at rest (SQLCipher): migration, wrong key, plain export, invalid key.

Runs standalone in the hub image:  python tests/test_dbcrypt.py
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import dbcrypt  # noqa: E402

KEY = "ab" * 32
OTHER = "cd" * 32


def _plain_db(path: str, wal: bool = True) -> None:
    c = sqlite3.connect(path)
    if wal:
        c.execute("PRAGMA journal_mode=WAL")
    c.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    c.executemany("INSERT INTO settings VALUES (?, ?)", [(f"k{i}", f"v{i}") for i in range(50)])
    c.commit()
    c.close()


def _with_key(k):
    if k is None:
        os.environ.pop("HUB_DB_KEY", None)
    else:
        os.environ["HUB_DB_KEY"] = k


def test_no_key_changes_nothing():
    _with_key(None)
    p = os.path.join(tempfile.mkdtemp(), "h.db")
    _plain_db(p)
    assert dbcrypt.encrypt_in_place(p) is False and dbcrypt.is_plaintext(p)


def test_migrates_plain_database_and_removes_plaintext():
    p = os.path.join(tempfile.mkdtemp(), "h.db")
    _plain_db(p)
    _with_key(KEY)
    try:
        assert dbcrypt.encrypt_in_place(p) is True
        assert not dbcrypt.is_plaintext(p)
        assert not any(os.path.exists(p + s) for s in ("-wal", "-shm", ".encrypting"))
        with open(p, "rb") as f:
            assert b"v49" not in f.read(), "row data must not be readable on disk"
        try:
            sqlite3.connect(p).execute("SELECT * FROM settings").fetchall()
            raise AssertionError("plain sqlite must not read it")
        except sqlite3.DatabaseError:
            pass
        c = dbcrypt.connect(p)
        assert c.execute("SELECT count(*) FROM settings").fetchone()[0] == 50
        c.close()
        assert dbcrypt.encrypt_in_place(p) is False, "second run is a no-op"
    finally:
        _with_key(None)


def test_wrong_key_is_refused():
    p = os.path.join(tempfile.mkdtemp(), "h.db")
    _plain_db(p)
    _with_key(KEY)
    dbcrypt.encrypt_in_place(p)
    _with_key(OTHER)
    try:
        try:
            dbcrypt.connect(p)
            raise AssertionError("wrong key must fail")
        except Exception as e:  # noqa: BLE001
            assert "file is not a database" in str(e) or "encrypted" in str(e), e
    finally:
        _with_key(None)


def test_export_plain_for_backups():
    d = tempfile.mkdtemp()
    p, out = os.path.join(d, "h.db"), os.path.join(d, "backup.db")
    _plain_db(p)
    _with_key(KEY)
    try:
        dbcrypt.encrypt_in_place(p)
        dbcrypt.export_plain(out, p)
    finally:
        _with_key(None)
    assert dbcrypt.is_plaintext(out)
    assert sqlite3.connect(out).execute("SELECT count(*) FROM settings").fetchone()[0] == 50


def test_db_module_opens_encrypted_store():
    p = os.path.join(tempfile.mkdtemp(), "h.db")
    _with_key(None)
    from app import db
    db.init(p)                      # plain, as before
    db.set_setting("hello", {"a": 1})
    _with_key(KEY)
    try:
        db.init(p)                  # converts, then opens encrypted
        assert db.get_setting("hello") == {"a": 1} and not dbcrypt.is_plaintext(p)
        db.set_setting("after", [1, 2])
        assert db.get_setting("after") == [1, 2]
    finally:
        _with_key(None)


def test_invalid_key_format():
    _with_key("not-hex")
    try:
        try:
            dbcrypt.key_hex()
            raise AssertionError("bad key must raise")
        except RuntimeError:
            pass
    finally:
        _with_key(None)


if __name__ == "__main__":
    failures = 0
    for _name in sorted(n for n in dict(globals()) if n.startswith("test_")):
        try:
            globals()[_name]()
            print("ok:", _name)
        except AssertionError as exc:
            failures += 1
            print("FAIL:", _name, "->", exc)
    print("ALL DB ENCRYPTION TESTS PASSED" if not failures else f"{failures} FAILURE(S)")
    sys.exit(1 if failures else 0)
