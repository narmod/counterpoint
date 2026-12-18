"""Articles taken down after publication.

Each article is checked again a few times after it came out (about 6 hours, 1 day and 3 days later). It
counts as removed when its page answers 404 / 410 (gone), 451 (unavailable for legal reasons), or now sends
the reader to the outlet's home page, twice in a row at least an hour apart (one failure can be a glitch).
Pages that refuse robots (401, 403, 429, 5xx) are not counted. A removed article keeps its headline and
summary here, with a link to its copy in the Internet Archive (Wayback Machine) when there is one.
"""
from __future__ import annotations

import asyncio
import logging
import time
from urllib.parse import quote, urlparse

import httpx

from .fetcher import USER_AGENT

log = logging.getLogger(__name__)

SCHEDULE = (6 * 3600, 24 * 3600, 72 * 3600)   # ages at which an article is checked
CONFIRM_AFTER = 3600
WAYBACK = "https://archive.org/wayback/available?url="


def verdict(url: str, status: int, final_url: str) -> str | None:
    """'gone', 'legal', 'home' (redirected to the home page) or None (still there, or cannot tell)."""
    if status in (404, 410):
        return "gone"
    if status == 451:
        return "legal"
    if 200 <= status < 300 and final_url and final_url != url:
        a, b = urlparse(url), urlparse(final_url)
        if len(a.path.strip("/")) > 3 and b.path.strip("/") in ("", "fr", "en", "index.html", "index.php"):
            return "home"
    return None


class Removed:
    def __init__(self, engine):
        self.engine = engine
        self.db = engine.db
        self.db.execute("CREATE TABLE IF NOT EXISTS url_checks (article_id INTEGER PRIMARY KEY, n INTEGER, "
                        "next REAL, suspect TEXT, suspect_at REAL, last_status INTEGER)")
        self.db.execute("CREATE TABLE IF NOT EXISTS removed (article_id INTEGER PRIMARY KEY, source_id TEXT, url TEXT, "
                        "title TEXT, summary TEXT, published REAL, detected REAL, reason TEXT, status INTEGER, "
                        "final_url TEXT, wayback TEXT)")
        self._ids: set[int] | None = None

    def ids(self) -> set[int]:
        if self._ids is None:
            self._ids = {r["article_id"] for r in self.db.query("SELECT article_id FROM removed")}
        return self._ids

    def due(self, limit: int = 60) -> list[dict]:
        now = time.time()
        return self.db.query(
            "SELECT a.id, a.url, a.published, a.source_id, a.title, a.summary, c.n, c.suspect, c.suspect_at "
            "FROM articles a LEFT JOIN url_checks c ON c.article_id = a.id "
            "WHERE a.published BETWEEN ? AND ? AND a.source_id != 'googlenews-local' AND a.url NOT LIKE '%news.google.%' "
            "AND a.id NOT IN (SELECT article_id FROM removed) "
            "AND (c.article_id IS NULL OR (c.n < ? AND c.next <= ?)) ORDER BY a.published LIMIT ?",
            (now - 6 * 86400, now - SCHEDULE[0], len(SCHEDULE), now, limit))

    async def _probe(self, client: httpx.AsyncClient, url: str) -> tuple[int, str]:
        """GET (some servers answer HEAD wrongly), without downloading the page body."""
        try:
            async with client.stream("GET", url) as r:
                return r.status_code, str(r.url)
        except httpx.HTTPError:
            return 0, ""

    async def _wayback(self, client: httpx.AsyncClient, url: str) -> str | None:
        try:
            r = await client.get(WAYBACK + quote(url, safe=""), timeout=15)
            snap = (r.json().get("archived_snapshots") or {}).get("closest") or {}
            return snap.get("url") if snap.get("available") else None
        except (httpx.HTTPError, ValueError):
            return None

    async def check(self, limit: int = 60) -> dict:
        rows = await asyncio.to_thread(self.due, limit)
        if not rows:
            return {"checked": 0, "removed": 0}
        now, found = time.time(), 0
        sem = asyncio.Semaphore(6)
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=8.0), follow_redirects=True,
                                     headers={"User-Agent": USER_AGENT}) as client:
            async def one(a: dict) -> None:
                nonlocal found
                async with sem:
                    status, final = await self._probe(client, a["url"])
                v = verdict(a["url"], status, final)
                n = (a["n"] or 0)
                if v and a["suspect"] and now - (a["suspect_at"] or now) >= CONFIRM_AFTER:
                    wb = await self._wayback(client, a["url"])
                    self.db.execute("INSERT OR REPLACE INTO removed VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                    (a["id"], a["source_id"], a["url"], a["title"], a["summary"], a["published"], now,
                                     v, status, final, wb))
                    found += 1
                    return
                if v:   # first failure: look again in an hour before believing it
                    self.db.execute("INSERT OR REPLACE INTO url_checks VALUES (?,?,?,?,?,?)",
                                    (a["id"], n, now + CONFIRM_AFTER, v, now, status))
                    return
                n += 1
                nxt = a["published"] + SCHEDULE[n] if n < len(SCHEDULE) else now + 10 ** 9
                self.db.execute("INSERT OR REPLACE INTO url_checks VALUES (?,?,?,?,?,?)",
                                (a["id"], n, max(nxt, now + 600), None, None, status))
            await asyncio.gather(*(one(a) for a in rows))
        self._ids = None
        return {"checked": len(rows), "removed": found}

    def list(self, days: int = 60) -> dict:
        smap = self.engine.source_map()
        rows = self.db.query("SELECT * FROM removed WHERE detected >= ? ORDER BY detected DESC",
                             (time.time() - days * 86400,))
        per: dict[str, int] = {}
        for r in rows:
            s = smap.get(r["source_id"], {})
            r.update(source_name=s.get("name") or r["source_id"], camp=s.get("camp"))
            per[r["source_name"]] = per.get(r["source_name"], 0) + 1
        checked = self.db.query("SELECT COUNT(*) AS n FROM url_checks")[0]["n"]
        return {"days": days, "results": rows, "by_outlet": sorted(per.items(), key=lambda x: -x[1]),
                "checked": checked}

    def purge(self, months: int = 12) -> None:
        self.db.execute("DELETE FROM removed WHERE detected < ?", (time.time() - months * 31 * 86400,))
        self.db.execute("DELETE FROM url_checks WHERE article_id NOT IN (SELECT id FROM articles)")
        self._ids = None
