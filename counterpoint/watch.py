"""Alerts ("veille"): saved keyword searches checked after every refresh.

Each alert lists the articles that match all its words (or "an exact phrase"), counts the new ones since the
reader last opened it, and can push a notification (ntfy, a Home Assistant webhook, or any JSON webhook).
"""
from __future__ import annotations

import logging
import re
import time

import httpx

from . import users
from .text import fold

log = logging.getLogger(__name__)
WINDOW_DAYS = 14
MAX_WATCHES = 50


def terms(query: str) -> list[str]:
    phrases = re.findall(r'"([^"]+)"', query)
    rest = re.sub(r'"[^"]*"', " ", query)
    words = [w for w in re.split(r"[\s,;]+", rest) if len(w) >= 2]
    return [fold(x).strip() for x in phrases + words if fold(x).strip()]


def matches(article: dict, words: list[str]) -> bool:
    text = " " + fold(f"{article.get('title') or ''} {article.get('summary') or ''}") + " "
    return bool(words) and all(w in text for w in words)


class Watches:
    def __init__(self, engine):
        self.engine = engine
        self.db = engine.db
        self.db.execute("CREATE TABLE IF NOT EXISTS watches (id INTEGER PRIMARY KEY AUTOINCREMENT, query TEXT, "
                        "created REAL, seen_ts REAL, notified_ts REAL, notify INTEGER DEFAULT 0)")
        users.ensure_owner(self.db, "watches")

    def _recent(self) -> list[dict]:
        """Recent articles that pass the reader's filters, without card details (added only where shown)."""
        since = time.time() - WINDOW_DAYS * 86400
        rows = self.db.query("SELECT * FROM articles WHERE published >= ? ORDER BY published DESC", (since,))
        return self.engine._filter(rows, None, None)

    def _match(self, w: dict, recent: list[dict]) -> list[dict]:
        words = terms(w["query"])
        return [a for a in recent if matches(a, words)]

    def list(self) -> list[dict]:
        rows = self.db.query("SELECT * FROM watches WHERE owner=? ORDER BY created DESC", (users.uid(),))
        if not rows:
            return []
        recent = self._recent()
        out = []
        for w in rows:
            hits = self._match(w, recent)
            out.append({**w, "notify": bool(w["notify"]), "total": len(hits),
                        "new": sum(1 for a in hits if a["fetched"] > (w["seen_ts"] or 0)),
                        "latest": hits[0]["title"] if hits else None})
        return out

    def get(self, watch_id: int, mark_seen: bool = True) -> dict | None:
        rows = self.db.query("SELECT * FROM watches WHERE id=? AND owner=?", (watch_id, users.uid()))
        if not rows:
            return None
        w = rows[0]
        hits = self._match(w, self._recent())
        self.engine._enrich(hits[:200])
        for a in hits:
            a["is_new"] = a["fetched"] > (w["seen_ts"] or 0)
        if mark_seen:
            self.db.execute("UPDATE watches SET seen_ts=? WHERE id=?", (time.time(), watch_id))
        return {**w, "notify": bool(w["notify"]), "articles": hits[:200], "total": len(hits)}

    def create(self, query: str, notify: bool = False) -> dict:
        query = " ".join(str(query or "").split())[:200]
        if not terms(query):
            raise ValueError("empty alert")
        if self.db.query("SELECT COUNT(*) AS n FROM watches WHERE owner=?", (users.uid(),))[0]["n"] >= MAX_WATCHES:
            raise ValueError("too many alerts")
        now = time.time()
        # existing articles are not "new": only what arrives after the alert is created
        wid = self.db.execute("INSERT INTO watches (query, created, seen_ts, notified_ts, notify, owner) "
                              "VALUES (?,?,?,?,?,?)", (query, now, now, now, int(bool(notify)), users.uid())).lastrowid
        return {"id": wid, "query": query}

    def update(self, watch_id: int, body: dict) -> None:
        if "notify" in body:
            self.db.execute("UPDATE watches SET notify=? WHERE id=? AND owner=?",
                            (int(bool(body["notify"])), watch_id, users.uid()))
        if body.get("query") and terms(body["query"]):
            self.db.execute("UPDATE watches SET query=? WHERE id=? AND owner=?",
                            (" ".join(str(body["query"]).split())[:200], watch_id, users.uid()))

    def delete(self, watch_id: int) -> None:
        self.db.execute("DELETE FROM watches WHERE id=? AND owner=?", (watch_id, users.uid()))

    def unread(self) -> int:
        return sum(w["new"] for w in self.list())

    # -- notifications ------------------------------------------------------------------------
    def due(self) -> list[dict]:
        """Alerts with notifications on and articles fetched since the last push (marked as pushed)."""
        watches = self.db.query("SELECT * FROM watches WHERE notify=1")
        if not watches:
            return []
        recent, out, now = self._recent(), [], time.time()
        for w in watches:
            fresh = [a for a in self._match(w, recent) if a["fetched"] > (w["notified_ts"] or 0)]
            self.db.execute("UPDATE watches SET notified_ts=? WHERE id=?", (now, w["id"]))
            if fresh:
                out.append({"title": w["query"], "path": f"watch/{w['id']}", "articles": fresh})
        return out


async def push(cfg: dict, items: list[dict]) -> int:
    """Send one notification per item ({"title", "path", "articles"}) to ntfy or a JSON webhook."""
    url = (cfg or {}).get("url") or ""
    if not url.startswith(("http://", "https://")) or not items:
        return 0
    base = (cfg.get("base_url") or "").rstrip("/")
    sent = 0
    async with httpx.AsyncClient(timeout=15) as client:
        for it in items:
            fresh = it["articles"]
            title = f"Counterpoint · {it['title'][:80]} : {len(fresh)}"
            lines = [f"• {a['title']} ({a.get('source_name')})" for a in fresh[:5]]
            link = f"{base}/#/{it['path']}" if base else ""
            try:
                if (cfg.get("kind") or "ntfy") == "ntfy":
                    params = {"title": title, "tags": "newspaper"}   # query parameters: UTF-8 safe
                    if link:
                        params["click"] = link
                    r = await client.post(url, content="\n".join(lines).encode(), params=params)
                else:
                    r = await client.post(url, json={"title": title, "message": "\n".join(lines), "url": link,
                                                     "query": it["title"], "count": len(fresh),
                                                     "articles": [{"title": a["title"], "url": a["url"],
                                                                   "source": a.get("source_name")} for a in fresh[:10]]})
                r.raise_for_status()
                sent += 1
            except httpx.HTTPError as exc:
                log.warning("notification failed: %s", exc)
    return sent
