"""Archives: a light copy of every headline (outlet, title, start of the summary, link, date, themes), kept for
months after the full articles are purged, with a full-text index. "Who said what, and when", on any subject."""
from __future__ import annotations

import json
import re
import time
from collections import Counter

from .text import clean_html

SUMMARY_CHARS = 280


def fts_query(q: str) -> str:
    """Words of the reader's search turned into an FTS5 query: all words must appear (prefix match on the last
    one), "exact phrases" kept, -word excluded. Anything else is dropped, so no FTS syntax error can reach SQLite."""
    parts, neg = [], []
    for m in re.finditer(r'(-?)"([^"]+)"|(-?)(\S+)', q or ""):
        if m.group(2):
            words = re.findall(r"\w+", m.group(2))
            if words:
                (neg if m.group(1) else parts).append('"' + " ".join(words) + '"')
        else:
            words = re.findall(r"\w+", m.group(4))
            for w in words:
                (neg if m.group(3) else parts).append('"' + w + '"')
    if not parts:
        return ""
    if not parts[-1].count(" ") and not q.rstrip().endswith('"'):
        parts[-1] += "*"
    out = " AND ".join(parts)
    for n in neg:
        out += " NOT " + n
    return out


class Archive:
    def __init__(self, engine):
        self.engine = engine
        self.db = engine.db
        self.db.execute("CREATE TABLE IF NOT EXISTS archive (id INTEGER PRIMARY KEY, guid TEXT UNIQUE, source_id TEXT, "
                        "title TEXT, summary TEXT, url TEXT, published REAL, themes TEXT, scope TEXT, region TEXT, "
                        "dept TEXT, commune TEXT)")
        self.db.execute("CREATE INDEX IF NOT EXISTS ix_archive_published ON archive(published)")
        self.db.execute("CREATE INDEX IF NOT EXISTS ix_archive_source ON archive(source_id)")
        try:
            self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS archive_fts USING fts5(title, summary, content='archive', "
                            "content_rowid='id', tokenize='unicode61 remove_diacritics 2')")
            self.fts = True
        except Exception:  # noqa: BLE001 - SQLite built without FTS5: plain LIKE search
            self.fts = False
        if not self.db.get("archive_filled"):
            self.fill_from_articles()

    def fill_from_articles(self) -> int:
        """First start: everything already collected goes to the archive."""
        rows = self.db.query("SELECT guid, source_id, title, summary, url, published, themes, scope, region, dept, "
                             "commune FROM articles")
        n = self.add(rows)
        self.db.put("archive_filled", True)
        return n

    def add(self, rows: list[dict]) -> int:
        if not rows:
            return 0
        before = self.db.query("SELECT COUNT(*) AS n FROM archive")[0]["n"]
        vals = []
        for r in rows:
            s = clean_html(r.get("summary") or "")
            if len(s) > SUMMARY_CHARS:
                s = s[:SUMMARY_CHARS - 1].rsplit(" ", 1)[0] + "…"
            th = r.get("themes")
            vals.append((r["guid"], r["source_id"], r["title"], s, r["url"], r["published"],
                         th if isinstance(th, str) else json.dumps(th or []), r.get("scope"), r.get("region"),
                         r.get("dept"), r.get("commune")))
        self.db.executemany("INSERT OR IGNORE INTO archive(guid, source_id, title, summary, url, published, themes, "
                            "scope, region, dept, commune) VALUES (?,?,?,?,?,?,?,?,?,?,?)", vals)
        self._index()
        return self.db.query("SELECT COUNT(*) AS n FROM archive")[0]["n"] - before

    def _index(self) -> None:
        """Index the rows added since the last call. (With an external-content FTS table, "rowid IN archive_fts"
        reads the content table, so the last indexed id is kept instead.)"""
        if not self.fts:
            return
        last = self.db.get("archive_fts_max", 0)
        top = self.db.query("SELECT MAX(id) AS m FROM archive")[0]["m"] or 0
        if top > last:
            self.db.execute("INSERT INTO archive_fts(rowid, title, summary) SELECT id, title, summary FROM archive "
                            "WHERE id > ?", (last,))
            # straight to the kv table: db.put would also drop the engine's caches at every refresh
            self.db.execute("INSERT INTO kv(key, value) VALUES('archive_fts_max', ?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(top),))

    def retitle(self, guid: str, title: str, summary: str | None) -> None:
        """A headline changed: the archive keeps the latest one (the history is in title_changes)."""
        rows = self.db.query("SELECT id, title, summary FROM archive WHERE guid=?", (guid,))
        if not rows:
            return
        r = rows[0]
        s = clean_html(summary or "")[:SUMMARY_CHARS]
        if self.fts:
            self.db.execute("INSERT INTO archive_fts(archive_fts, rowid, title, summary) VALUES('delete', ?, ?, ?)",
                            (r["id"], r["title"], r["summary"]))
        self.db.execute("UPDATE archive SET title=?, summary=? WHERE id=?", (title, s, r["id"]))
        if self.fts:
            self.db.execute("INSERT INTO archive_fts(rowid, title, summary) VALUES(?,?,?)", (r["id"], title, s))

    def purge(self, months: int) -> None:
        limit = time.time() - months * 30.5 * 86400
        old = self.db.query("SELECT id, title, summary FROM archive WHERE published < ?", (limit,))
        if not old:
            return
        if self.fts:
            self.db.executemany("INSERT INTO archive_fts(archive_fts, rowid, title, summary) VALUES('delete', ?, ?, ?)",
                                [(r["id"], r["title"], r["summary"]) for r in old])
        self.db.execute("DELETE FROM archive WHERE published < ?", (limit,))

    def status(self) -> dict:
        r = self.db.query("SELECT COUNT(*) AS n, MIN(published) AS first FROM archive")[0]
        return {"articles": r["n"], "since": r["first"], "fts": self.fts}

    def search(self, q: str, since: float | None = None, until: float | None = None, camp: str | None = None,
               source: str | None = None, theme: str | None = None, sort: str = "date", limit: int = 100,
               offset: int = 0) -> dict:
        smap = self.engine.source_map()
        where, params = ["1=1"], []
        if since:
            where.append("a.published >= ?"); params.append(since)
        if until:
            where.append("a.published < ?"); params.append(until)
        if source:
            where.append("a.source_id = ?"); params.append(source)
        if theme:
            where.append("a.themes LIKE ?"); params.append(f'%"{theme}"%')
        if camp in ("mainstream", "independent"):
            ids = [sid for sid, s in smap.items() if s.get("camp") == camp]
            where.append(f"a.source_id IN ({','.join('?' * len(ids)) or 'NULL'})"); params += ids
        match = fts_query(q) if self.fts else ""
        if match:
            sql = (f"SELECT a.*, bm25(archive_fts, 3.0, 1.0) AS rank FROM archive_fts JOIN archive a ON a.id = archive_fts.rowid "
                   f"WHERE archive_fts MATCH ? AND {' AND '.join(where)}")
            params = [match, *params]
        elif q.strip():
            words = [w for w in re.findall(r"\w+", q) if len(w) > 1]
            for w in words:
                where.append("(a.title LIKE ? OR a.summary LIKE ?)"); params += [f"%{w}%", f"%{w}%"]
            sql = f"SELECT a.*, 0 AS rank FROM archive a WHERE {' AND '.join(where)}"
        else:
            sql = f"SELECT a.*, 0 AS rank FROM archive a WHERE {' AND '.join(where)}"
        rows = self.db.query(sql + " LIMIT 20000", params)
        # how often the subject came up, week by week, on each side
        weeks: dict[str, Counter] = {}
        outlets = Counter()
        for r in rows:
            src = smap.get(r["source_id"], {})
            wk = time.strftime("%G-W%V", time.localtime(r["published"]))
            weeks.setdefault(wk, Counter())[src.get("camp") or "other"] += 1
            outlets[src.get("name") or r["source_id"]] += 1
        if sort == "relevance" and match:
            rows.sort(key=lambda r: r["rank"])
        elif sort == "oldest":
            rows.sort(key=lambda r: r["published"])
        else:
            rows.sort(key=lambda r: -r["published"])
        page = rows[offset: offset + limit]
        for r in page:
            src = smap.get(r["source_id"], {})
            r["source_name"], r["camp"] = src.get("name") or r["source_id"], src.get("camp")
            r["themes"] = json.loads(r["themes"] or "[]")
            r.pop("rank", None)
        first = min((r["published"] for r in rows), default=None)
        return {"total": len(rows), "truncated": len(rows) >= 20000, "results": page,
                "weeks": [{"week": k, **v} for k, v in sorted(weeks.items())],
                "outlets": outlets.most_common(15), "first": first,
                "first_outlets": sorted({smap.get(r["source_id"], {}).get("name") or r["source_id"]
                                         for r in rows if first and r["published"] - first < 6 * 3600})[:6]}

