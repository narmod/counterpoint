"""SQLite storage. One file, no server, easy to back up."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL,
    feed_url TEXT,
    guid TEXT NOT NULL UNIQUE,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT,
    image TEXT,
    author TEXT,
    published REAL NOT NULL,
    fetched REAL NOT NULL,
    lang TEXT,
    themes TEXT DEFAULT '[]',
    scope TEXT,
    country TEXT,
    region TEXT,
    dept TEXT,
    commune TEXT,
    lat REAL,
    lon REAL,
    topic_id INTEGER
);
CREATE INDEX IF NOT EXISTS ix_articles_published ON articles(published);
CREATE INDEX IF NOT EXISTS ix_articles_topic ON articles(topic_id);
CREATE INDEX IF NOT EXISTS ix_articles_source ON articles(source_id);

CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY,
    title TEXT,
    first_ts REAL,
    last_ts REAL,
    article_count INTEGER,
    source_count INTEGER,
    mainstream_count INTEGER,
    independent_count INTEGER,
    themes TEXT DEFAULT '[]',
    terms TEXT DEFAULT '[]',
    digest TEXT
);

CREATE TABLE IF NOT EXISTS feed_state (
    url TEXT PRIMARY KEY,
    etag TEXT,
    modified TEXT,
    last_ok REAL,
    last_error TEXT,
    last_count INTEGER
);

CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS favorites (owner TEXT NOT NULL DEFAULT '', article_id INTEGER, added REAL,
                                      PRIMARY KEY (owner, article_id));
CREATE TABLE IF NOT EXISTS article_text (article_id INTEGER PRIMARY KEY, fetched REAL, data TEXT);
"""


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.lock = threading.RLock()
        from .users import migrate
        migrate(self)
        cols = {r["name"] for r in self.query("PRAGMA table_info(feed_state)")}
        for col, kind in (("quiet", "INTEGER"), ("fails", "INTEGER"), ("next_at", "REAL")):
            if col not in cols:
                self.execute(f"ALTER TABLE feed_state ADD COLUMN {col} {kind}")

    def query(self, sql: str, params: tuple | list = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def execute(self, sql: str, params: tuple | list = ()) -> sqlite3.Cursor:
        with self.lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur

    def executemany(self, sql: str, rows: list) -> None:
        with self.lock:
            self.conn.executemany(sql, rows)
            self.conn.commit()

    def get(self, key: str, default=None):
        rows = self.query("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    on_put = None   # called after every write of a setting (the engine drops its caches)

    def put(self, key: str, value) -> None:
        self.execute("INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (key, json.dumps(value, ensure_ascii=False)))
        if self.on_put:
            self.on_put(key)
