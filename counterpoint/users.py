"""Who is reading: one profile per Home Assistant user.

Behind the Home Assistant gateway (ingress), Home Assistant tells the app who is signed in with the
X-Remote-User-Id / -Name / -Display-Name headers. Each user then has their own favourites, reading diet,
stars, alerts and followed stories. Without the headers (plain access on the home network) the reader is the
default profile "", which keeps everything recorded before profiles existed.

The headers are not a password: anyone on the home network could send them. That is fine at home; the
admin pages keep their own password.
"""
from __future__ import annotations

import re
import time
from contextvars import ContextVar

current: ContextVar[str] = ContextVar("counterpoint_user", default="")
_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def uid() -> str:
    """The current reader's id ("" = default profile)."""
    return current.get()


def ensure_owner(db, table: str) -> None:
    """Add the owner column to an existing table (old rows belong to the default profile)."""
    cols = {r["name"] for r in db.query(f"PRAGMA table_info({table})")}
    if cols and "owner" not in cols:
        db.execute(f"ALTER TABLE {table} ADD COLUMN owner TEXT NOT NULL DEFAULT ''")


def migrate(db) -> None:
    """favorites had one row per article: it now has one per (reader, article)."""
    cols = {r["name"] for r in db.query("PRAGMA table_info(favorites)")}
    if "owner" not in cols:
        with db.lock:
            db.conn.executescript("""
                CREATE TABLE favorites_new (owner TEXT NOT NULL DEFAULT '', article_id INTEGER, added REAL,
                                            PRIMARY KEY (owner, article_id));
                INSERT INTO favorites_new (owner, article_id, added) SELECT '', article_id, added FROM favorites;
                DROP TABLE favorites;
                ALTER TABLE favorites_new RENAME TO favorites;
            """)
    db.execute("CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, name TEXT, display TEXT, first REAL, last REAL)")


class UserMiddleware:
    """Pure ASGI middleware: reads the Home Assistant headers and sets the current reader."""

    def __init__(self, app, db=None):
        self.app = app
        self.db = db
        self._seen: dict[str, float] = {}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        h = {k.decode("latin-1").lower(): v.decode("utf-8", "replace") for k, v in scope.get("headers", [])}
        user = (h.get("x-remote-user-id") or "").strip()
        if not _ID.match(user):
            user = ""
        if user and self.db is not None and time.time() - self._seen.get(user, 0) > 300:
            self._seen[user] = time.time()
            name = (h.get("x-remote-user-name") or "")[:80]
            display = (h.get("x-remote-user-display-name") or name)[:80]
            now = time.time()
            self.db.execute("INSERT INTO users (id, name, display, first, last) VALUES (?,?,?,?,?) "
                            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, display=excluded.display, "
                            "last=excluded.last", (user, name, display, now, now))
        token = current.set(user)
        try:
            await self.app(scope, receive, send)
        finally:
            current.reset(token)


def me(db) -> dict:
    user = uid()
    if not user:
        return {"id": "", "name": None, "display": None, "ha": False}
    rows = db.query("SELECT * FROM users WHERE id=?", (user,))
    r = rows[0] if rows else {}
    return {"id": user, "name": r.get("name"), "display": r.get("display") or r.get("name"), "ha": True}


def list_users(db) -> list[dict]:
    out = [{"id": "", "display": None, "favorites": 0, "reads": 0, "watches": 0, "stories": 0}]
    out += [{"id": r["id"], "display": r["display"] or r["name"], "last": r["last"]}
            for r in db.query("SELECT * FROM users ORDER BY last DESC")]
    for u in out:
        for t in ("favorites", "reads", "watches", "stories"):
            try:
                u[t] = db.query(f"SELECT COUNT(*) AS n FROM {t} WHERE owner=?", (u["id"],))[0]["n"]
            except Exception:  # noqa: BLE001 - a table not created yet
                u[t] = 0
    return out


def copy_profile(db, src: str, dst: str) -> dict:
    """Give a profile a copy of another one's favourites, stars, alerts and reading diet (not stories)."""
    n = {}
    n["favorites"] = db.execute("INSERT OR IGNORE INTO favorites (owner, article_id, added) "
                                "SELECT ?, article_id, added FROM favorites WHERE owner=?", (dst, src)).rowcount
    n["reads"] = db.execute("INSERT INTO reads (article_id, source_id, themes, ts, how, owner) "
                            "SELECT article_id, source_id, themes, ts, how, ? FROM reads WHERE owner=?",
                            (dst, src)).rowcount
    n["watches"] = db.execute("INSERT INTO watches (query, created, seen_ts, notified_ts, notify, owner) "
                              "SELECT query, created, seen_ts, notified_ts, 0, ? FROM watches WHERE owner=?",
                              (dst, src)).rowcount
    trust = db.get("user_trust") or {}
    if src == "":
        prefs = db.get("source_prefs") or {}
        mine = {k: v["trust"] for k, v in prefs.items() if v.get("trust")}
    else:
        mine = dict(trust.get(src) or {})
    if dst == "":
        prefs = db.get("source_prefs") or {}
        for k, v in mine.items():
            prefs.setdefault(k, {})["trust"] = v
        db.put("source_prefs", prefs)
    else:
        trust[dst] = {**mine, **(trust.get(dst) or {})}
        db.put("user_trust", trust)
    n["stars"] = len(mine)
    return n
