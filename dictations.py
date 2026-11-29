"""Durable FIFO of dictated prompts. Only a confirmed delivery removes the text – or old age:

One connection for the whole process (the bridge polls this twice a second per session), guarded
by a lock; the table is created once. Every row carries the time it was added, and prune()
drops rows older than MAX_AGE_S (a session that never picked its text up is long gone by then)
and keeps at most MAX_ROWS, so the file cannot grow without bound."""
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

MAX_AGE_S = 30 * 24 * 3600
MAX_ROWS = 1000


class Dictations:
    def __init__(self, run):
        self.path = Path(run) / "dictations.sqlite3"
        self._db = None
        self._lock = threading.RLock()

    def _open(self):
        if self._db is not None and self.path.exists():
            return self._db
        if self._db is not None:                 # file removed underneath us: start over
            try:
                self._db.close()
            except sqlite3.Error:
                pass
            self._db = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(self.path, os.O_WRONLY | os.O_CREAT, 0o600))
        db = sqlite3.connect(self.path, check_same_thread=False, timeout=5)
        db.row_factory = sqlite3.Row
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS prompts
                       (id TEXT PRIMARY KEY, session TEXT, text TEXT, pending INTEGER, ts REAL)""")
            cols = {row["name"] for row in db.execute("PRAGMA table_info(prompts)")}
            if "ts" not in cols:                 # older file: add the column, start the clock now
                db.execute("ALTER TABLE prompts ADD COLUMN ts REAL")
                db.execute("UPDATE prompts SET ts=?", (time.time(),))
        self._db = db
        return db

    @contextmanager
    def connect(self):
        with self._lock:
            db = self._open()
            with db:
                yield db

    def close(self):
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def add(self, session, text, pending=False):
        ident = uuid.uuid4().hex
        with self.connect() as db:
            db.execute("INSERT INTO prompts (id, session, text, pending, ts) VALUES (?, ?, ?, ?, ?)",
                       (ident, session, text, pending, time.time()))
        return ident

    def first(self, session):
        if not self.path.exists():
            return None
        with self.connect() as db:
            row = db.execute("SELECT id, text FROM prompts WHERE session=? AND pending=1 "
                             "ORDER BY rowid LIMIT 1", (session,)).fetchone()
            return dict(row) if row else None

    def ack(self, session, ident):
        with self.connect() as db:
            db.execute("DELETE FROM prompts WHERE session=? AND id=?", (session, ident))

    def take_legacy(self, session):
        if not self.path.exists():
            return []
        with self.connect() as db:
            rows = db.execute("SELECT text FROM prompts WHERE session=? AND pending=1 ORDER BY rowid",
                              (session,)).fetchall()
            if rows:
                db.execute("UPDATE prompts SET pending=0 WHERE session=? AND pending=1", (session,))
            return [row["text"] for row in rows]

    def drafts(self):
        if not self.path.exists():
            return []
        with self.connect() as db:
            return db.execute("SELECT session, text FROM prompts ORDER BY rowid").fetchall()

    def clear(self):
        """Delete every stored dictation and return the removed rows."""
        if not self.path.exists():
            return []
        with self.connect() as db:
            rows = db.execute("SELECT session, text FROM prompts ORDER BY rowid").fetchall()
            db.execute("DELETE FROM prompts")
            return rows

    def prune(self, max_age=MAX_AGE_S, max_rows=MAX_ROWS, now=None):
        """Drop rows older than max_age and all but the newest max_rows. -> rows removed."""
        if not self.path.exists():
            return 0
        now = time.time() if now is None else now
        with self.connect() as db:
            n = db.execute("DELETE FROM prompts WHERE ts IS NOT NULL AND ts < ?",
                           (now - max_age,)).rowcount
            n += db.execute("DELETE FROM prompts WHERE rowid NOT IN "
                            "(SELECT rowid FROM prompts ORDER BY rowid DESC LIMIT ?)",
                            (max_rows,)).rowcount
            return n
