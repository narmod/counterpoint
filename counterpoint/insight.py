"""Behind the news: copies of the same text across outlets, headlines changed after publication, and what each
outlet covers, ignores and how fast. Everything is computed from the articles already collected, without AI."""
from __future__ import annotations

import json
import math
import re
import statistics
import time
from collections import Counter, defaultdict
from functools import lru_cache

from .registries import further_reading
from .text import clean_html, fold, tokens, words

# agencies whose name in a byline or a credit line means the text is (at least partly) theirs
WIRE_RE = re.compile(r"(?:\(|\bavec |\bsource ?: ?|\bcr[ée]dit ?: ?|^|\s[-–—]\s)(AFP|Reuters|Belga|ATS|ANSA|dpa|EFE|"
                     r"Bloomberg|Xinhua|TASS|Anadolu)\b", re.I)
AP_RE = re.compile(r"\(AP\)|\bAssociated Press\b")   # "AP" alone is too common (AP-HP…)
SHINGLE = 4            # words per shingle
MIN_SHINGLES = 10      # about 13 words: shorter texts are too short to call a copy
COPY_THRESHOLD = 0.6   # share of the shorter text found word for word in the other
COMMON_SHINGLE = 25    # a shingle shared by more articles than this is a stock phrase, not a copy


def wire_of(article: dict) -> str | None:
    return _wire(article.get("author") or "", article.get("summary") or "", article.get("title") or "")


@lru_cache(maxsize=50_000)   # the same articles are shown again and again: run the regexes once per text
def _wire(author: str, summary: str, title: str) -> str | None:
    for text in (author, summary, title):
        m = WIRE_RE.search(text)
        if m:
            name = m.group(1)
            return name.upper() if len(name) <= 5 and name.lower() != "reuters" else name.title()
        if AP_RE.search(text):
            return "AP"
    return None


def shingles(text: str) -> set[str]:
    w = [fold(x) for x in words(clean_html(text))]
    return {" ".join(w[i:i + SHINGLE]) for i in range(len(w) - SHINGLE + 1)}


def copy_groups(articles: list[dict], texts: dict[int, str] | None = None) -> list[dict]:
    """Groups of articles from different outlets whose text is largely the same, word for word.
    The earliest is shown as the first; `wire` names the agency credited, if any."""
    texts = texts or {}
    sh = {}
    for a in articles:
        s = shingles((a.get("title") or "") + " . " + (a.get("summary") or "") + " . " + texts.get(a["id"], "")[:4000])
        if len(s) >= MIN_SHINGLES:
            sh[a["id"]] = s
    index: dict[str, list[int]] = defaultdict(list)
    for aid, s in sh.items():
        for x in s:
            index[x].append(aid)
    shared: Counter = Counter()
    for ids in index.values():
        if 1 < len(ids) <= COMMON_SHINGLE:
            for i in range(len(ids)):
                for j in range(i + 1, len(ids)):
                    shared[(ids[i], ids[j])] += 1
    by_id = {a["id"]: a for a in articles}
    parent = {}

    def find(x):
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    sims: dict[int, float] = {}
    for (a, b), n in shared.items():
        if by_id[a]["source_id"] == by_id[b]["source_id"]:
            continue
        sim = n / min(len(sh[a]), len(sh[b]))
        if sim >= COPY_THRESHOLD:
            parent[find(a)] = find(b)
            sims[a] = max(sims.get(a, 0), sim)
            sims[b] = max(sims.get(b, 0), sim)
    groups: dict[int, list[int]] = defaultdict(list)
    for aid in sims:
        groups[find(aid)].append(aid)
    out = []
    for ids in groups.values():
        members = sorted((by_id[i] for i in ids), key=lambda a: a["published"])
        if len({m["source_id"] for m in members}) < 2:
            continue
        wires = Counter(w for w in (wire_of(m) for m in members) if w)
        out.append({
            "articles": [{"id": m["id"], "source_id": m["source_id"], "title": m["title"], "url": m["url"],
                          "published": m["published"], "wire": wire_of(m),
                          "similarity": round(sims.get(m["id"], 0), 2)} for m in members],
            "outlets": len({m["source_id"] for m in members}),
            "wire": wires.most_common(1)[0][0] if wires else None,
            "first": members[0]["published"],
        })
    out.sort(key=lambda g: (-g["outlets"], -g["first"]))
    return out


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", clean_html(s or "")).strip()


def changed(old: str | None, new: str | None) -> bool:
    """A real change, not a different spacing, quote or case."""
    o, n = fold(_norm(old)).replace("’", "'"), fold(_norm(new)).replace("’", "'")
    return bool(o and n) and re.sub(r"\W+", "", o) != re.sub(r"\W+", "", n)


def distinctive_words(mine: list[str], others: list[str], top: int = 12) -> list[str]:
    """Words this outlet uses much more than all the others (weighted log-odds with a prior)."""
    c1, c2, surface = Counter(), Counter(), defaultdict(Counter)
    for bag, texts in ((c1, mine), (c2, others)):
        for text in texts:
            for raw in words(text):
                tk = tokens(raw)
                if tk:
                    bag[tk[0]] += 1
                    if bag is c1:
                        surface[tk[0]][raw.lower()] += 1
    if not c1 or not c2:
        return []
    prior = c1 + c2
    a0, n1, n2 = sum(prior.values()), sum(c1.values()), sum(c2.values())
    z = {}
    for w, y1 in c1.items():
        if y1 < 3:
            continue
        p, y2 = prior[w], c2[w]
        l1 = math.log((y1 + p) / (n1 + a0 - y1 - p))
        l2 = math.log((y2 + p) / (n2 + a0 - y2 - p))
        z[w] = (l1 - l2) / math.sqrt(1 / (y1 + p) + 1 / (y2 + p))
    best = sorted(z.items(), key=lambda kv: -kv[1])
    return [surface[w].most_common(1)[0][0] for w, v in best if v > 1.0][:top]


class Insight:
    CACHE_S = 3600   # rebuilt after each refresh by the scheduler, so readers never wait for it

    def __init__(self, engine):
        self.engine = engine
        self.db = engine.db
        self.db.execute("CREATE TABLE IF NOT EXISTS title_changes (id INTEGER PRIMARY KEY, article_id INTEGER, "
                        "ts REAL, old_title TEXT, new_title TEXT, old_summary TEXT, new_summary TEXT)")
        self.db.execute("CREATE INDEX IF NOT EXISTS ix_title_changes_article ON title_changes(article_id)")
        self._copies = (0.0, None)

    # -- headlines changed after publication ----------------------------------------------
    def record_changes(self, source_id: str, items: list[dict]) -> int:
        """Called before new feed items are stored: an item already known whose headline (or summary) is not
        the same any more is a change. The article is updated and the old version kept."""
        if not items:
            return 0
        guids = [it["guid"] for it in items]
        known = {}
        for i in range(0, len(guids), 400):
            part = guids[i:i + 400]
            for r in self.db.query(f"SELECT id, guid, title, summary FROM articles WHERE source_id=? AND guid IN "
                                   f"({','.join('?' * len(part))})", [source_id, *part]):
                known[r["guid"]] = r
        n = 0
        now = time.time()
        for it in items:
            old = known.get(it["guid"])
            if not old:
                continue
            t_changed = changed(old["title"], it["title"])
            s_changed = changed(old["summary"], it["summary"]) and _summary_differs(old["summary"], it["summary"])
            if not (t_changed or s_changed):
                continue
            self.db.execute("INSERT INTO title_changes(article_id, ts, old_title, new_title, old_summary, new_summary) "
                            "VALUES(?,?,?,?,?,?)",
                            (old["id"], now, old["title"], it["title"],
                             old["summary"] if s_changed else None, it["summary"] if s_changed else None))
            self.db.execute("UPDATE articles SET title=?, summary=? WHERE id=?", (it["title"], it["summary"], old["id"]))
            archive = getattr(self.engine, "archive", None)
            if archive:
                archive.retitle(it["guid"], it["title"], it["summary"])
            n += 1
        return n

    def changes(self, source: str | None = None, limit: int = 100) -> list[dict]:
        sql = ("SELECT c.*, a.source_id, a.url, a.published, a.title AS current_title FROM title_changes c "
               "JOIN articles a ON a.id = c.article_id")
        params: list = []
        if source:
            sql += " WHERE a.source_id=?"
            params.append(source)
        sql += " ORDER BY c.ts DESC LIMIT ?"
        params.append(limit)
        rows = self.db.query(sql, params)
        # one entry per article, with every version in order
        by_article: dict[int, dict] = {}
        for r in sorted(rows, key=lambda r: r["ts"]):
            e = by_article.setdefault(r["article_id"], {
                "article_id": r["article_id"], "source_id": r["source_id"], "url": r["url"],
                "published": r["published"], "current_title": r["current_title"], "versions": [], "last": r["ts"]})
            if not e["versions"]:
                e["versions"].append({"ts": r["published"], "title": r["old_title"], "summary": r["old_summary"]})
            e["versions"].append({"ts": r["ts"], "title": r["new_title"], "summary": r["new_summary"]})
            e["last"] = r["ts"]
        return sorted(by_article.values(), key=lambda e: -e["last"])

    # -- copies -------------------------------------------------------------------------------
    def copies(self, hours: float = 72, refresh: bool = False) -> list[dict]:
        ts, data = self._copies
        if data is not None and not refresh and time.time() - ts < self.CACHE_S and hours == 72:
            return data
        since = time.time() - hours * 3600
        arts = self.db.query("SELECT id, source_id, title, summary, author, url, published, topic_id FROM articles "
                             "WHERE published >= ? AND source_id NOT LIKE 'googlenews%'", (since,))
        texts = {}
        for r in self.db.query("SELECT t.article_id, t.data FROM article_text t JOIN articles a ON a.id=t.article_id "
                               "WHERE a.published >= ?", (since,)):
            try:
                blocks = json.loads(r["data"]).get("blocks") or []
                texts[r["article_id"]] = " ".join(b.get("text", "") for b in blocks)
            except (ValueError, AttributeError):
                pass
        data = copy_groups(arts, texts)
        if hours == 72:
            self._copies = (time.time(), data)
        return data

    def marks(self) -> tuple[dict, set]:
        """For article cards everywhere: which articles reprint an earlier text (and whose), which were reprinted,
        and which had their headline changed. Uses the cached copy groups (refreshed every 10 minutes)."""
        smap = self.engine.source_map()
        copies: dict[int, dict] = {}
        for g in self.copies():
            first = g["articles"][0]
            first_name = smap.get(first["source_id"], {}).get("name") or first["source_id"]
            copies[first["id"]] = {"reprinted": len(g["articles"]) - 1, "wire": g["wire"]}
            for a in g["articles"][1:]:
                copies[a["id"]] = {"copy_of": first_name, "copy_of_id": first["id"],
                                   "similarity": a["similarity"], "wire": g["wire"]}
        changed_ids = {r["article_id"] for r in self.db.query("SELECT DISTINCT article_id FROM title_changes")}
        return copies, changed_ids

    # -- one outlet -----------------------------------------------------------------------------
    def source_stats(self, source_id: str) -> dict | None:
        smap = self.engine.source_map()
        src = smap.get(source_id)
        if not src:
            return None
        days = max(1, int(self.engine.settings.get("retention_days", 7)))
        since = time.time() - days * 86400
        all_arts = self.db.query("SELECT id, source_id, title, summary, author, themes, published, topic_id "
                                 "FROM articles WHERE published >= ? AND source_id NOT LIKE 'googlenews%'", (since,))
        mine = [a for a in all_arts if a["source_id"] == source_id]
        enabled = {s["id"] for s in smap.values() if s.get("enabled")}
        others = [a for a in all_arts if a["source_id"] != source_id and a["source_id"] in enabled]
        out = {"source": {k: src.get(k) for k in ("id", "name", "camp", "scope", "country", "site", "independence",
                                                  "owners", "funding", "paywall", "lang", "trust", "enabled", "state_media")},
               "days": days, "articles": len(mine), "per_day": round(len(mine) / days, 1)}
        wd = self.engine.wikidata.data.get(source_id) or {}
        out["further"] = further_reading(src.get("country"))
        if wd.get("item"):
            out["further"].insert(0, {"key": "wikidata", "url": f"https://www.wikidata.org/wiki/{wd['item']}"})
        if not mine:
            return out

        # themes: share of this outlet's articles vs. share among all the others
        def shares(arts):
            c = Counter(t for a in arts for t in json.loads(a["themes"] or "[]"))
            n = len(arts) or 1
            return {k: v / n for k, v in c.items()}
        sm, so = shares(mine), shares(others)
        out["themes"] = sorted(({"theme": k, "share": round(sm.get(k, 0), 3), "others": round(so.get(k, 0), 3)}
                                for k in set(sm) | set(so)),
                               key=lambda x: (-x["share"], -x["others"]))

        # stories: covered, ignored, how fast
        topics = {t["id"]: t for t in self.db.query("SELECT id, title, first_ts, source_count FROM topics")}
        first_by_topic: dict[int, float] = {}
        for a in mine:
            if a["topic_id"] in topics:
                first_by_topic[a["topic_id"]] = min(first_by_topic.get(a["topic_id"], 1e18), a["published"])
        out["topics_covered"] = len(first_by_topic)
        out["topics_total"] = len(topics)
        if src.get("scope") in ("national", "international"):
            out["ignored"] = [{"id": t["id"], "title": t["title"], "outlets": t["source_count"]}
                              for t in sorted(topics.values(), key=lambda t: -t["source_count"])
                              if t["id"] not in first_by_topic][:8]
        delays = [(first_by_topic[tid] - topics[tid]["first_ts"]) / 60 for tid in first_by_topic]
        if delays:
            out["median_delay_min"] = round(statistics.median(delays))
            out["first_count"] = sum(1 for d in delays if d <= 1)

        # copies and agency credits
        groups = self.copies()
        copied = sum(1 for g in groups for a in g["articles"][1:] if a["source_id"] == source_id)
        out["copies"] = copied
        out["wire_credit"] = sum(1 for a in mine if wire_of(a))
        out["original_share"] = round(1 - (copied / len(mine)), 3)

        # words this outlet uses more than the others
        out["words"] = distinctive_words([(a["title"] or "") + " " + (a["summary"] or "") for a in mine],
                                         [(a["title"] or "") + " " + (a["summary"] or "") for a in others])
        out["title_changes"] = self.db.query(
            "SELECT COUNT(*) AS n FROM title_changes c JOIN articles a ON a.id=c.article_id WHERE a.source_id=?",
            (source_id,))[0]["n"]
        # hour of publication (local time of the server)
        hours = Counter(time.localtime(a["published"]).tm_hour for a in mine)
        out["hours"] = [hours.get(h, 0) for h in range(24)]
        return out

    def outlets_table(self) -> list[dict]:
        """One line per enabled outlet: volume, originality, speed, headline changes. For the comparison table."""
        smap = self.engine.source_map()
        days = max(1, int(self.engine.settings.get("retention_days", 7)))
        since = time.time() - days * 86400
        counts = Counter(r["source_id"] for r in self.db.query(
            "SELECT source_id FROM articles WHERE published >= ?", (since,)))
        wires = Counter()
        for r in self.db.query("SELECT source_id, author, summary, title FROM articles WHERE published >= ?", (since,)):
            if wire_of(r):
                wires[r["source_id"]] += 1
        copied = Counter(a["source_id"] for g in self.copies() for a in g["articles"][1:])
        first_cp = Counter(g["articles"][0]["source_id"] for g in self.copies())
        changes = Counter(r["source_id"] for r in self.db.query(
            "SELECT a.source_id FROM title_changes c JOIN articles a ON a.id=c.article_id"))
        topics = {t["id"]: t["first_ts"] for t in self.db.query("SELECT id, first_ts FROM topics")}
        firsts: dict[tuple, float] = {}
        for r in self.db.query("SELECT source_id, topic_id, MIN(published) AS p FROM articles "
                               "WHERE topic_id IS NOT NULL GROUP BY source_id, topic_id"):
            if r["topic_id"] in topics:
                firsts[(r["source_id"], r["topic_id"])] = (r["p"] - topics[r["topic_id"]]) / 60
        delays = defaultdict(list)
        for (sid, _), d in firsts.items():
            delays[sid].append(d)
        out = []
        for sid, s in smap.items():
            if not s.get("enabled") or not counts.get(sid):
                continue
            n = counts[sid]
            out.append({"id": sid, "name": s.get("name"), "camp": s.get("camp"), "articles": n,
                        "copies": copied.get(sid, 0), "copied_from": first_cp.get(sid, 0),
                        "original_share": round(1 - copied.get(sid, 0) / n, 3), "wire_credit": wires.get(sid, 0),
                        "title_changes": changes.get(sid, 0), "topics": len(delays.get(sid, [])),
                        "median_delay_min": round(statistics.median(delays[sid])) if delays.get(sid) else None,
                        "score": (s.get("independence") or {}).get("score")})
        out.sort(key=lambda x: -x["articles"])
        return out

    def benchmark(self) -> list[dict]:
        """Every outlet of the catalogue, with what we know about it (who owns it, how it is funded, the
        independence score) and what we measured on its articles. For the « Les médias » page."""
        measured = {r["id"]: r for r in self.outlets_table()}
        removed = Counter(r["source_id"] for r in self.db.query("SELECT source_id FROM removed"))
        n_topics = self.db.query("SELECT COUNT(*) AS n FROM topics")[0]["n"] or 0
        out = []
        for sid, s in self.engine.source_map().items():
            if sid.startswith("googlenews"):
                continue
            ind = s.get("independence") or {}
            owners = ((s.get("owners") or {}).get("ultimate")) or []
            m = measured.get(sid, {})
            out.append({
                "id": sid, "name": s.get("name"), "site": s.get("site"), "camp": s.get("camp"),
                "country": s.get("country"), "scope": s.get("scope"), "lang": s.get("lang"),
                "paywall": s.get("paywall"), "enabled": bool(s.get("enabled")), "trust": s.get("trust"),
                "funding": (s.get("funding") or {}).get("model"),
                "owner": owners[0]["name"] if owners else None,
                "owner_kind": owners[0]["kind"] if owners else None,
                "owners": [o["name"] for o in owners],
                "owners_from": (s.get("owners") or {}).get("from") or ("dataset" if owners else None),
                "state_media": (s.get("state_media") or {}).get("class"),
                "score": ind.get("score"), "confidence": ind.get("confidence"),
                "articles": m.get("articles", 0), "original_share": m.get("original_share"),
                "copied_from": m.get("copied_from", 0), "wire_credit": m.get("wire_credit", 0),
                "median_delay_min": m.get("median_delay_min"), "title_changes": m.get("title_changes", 0),
                "topics": m.get("topics", 0),
                "coverage": round(m["topics"] / n_topics, 3) if m.get("topics") and n_topics else None,
                "removed": removed.get(sid, 0),
            })
        out.sort(key=lambda x: (-x["articles"], x["name"] or ""))
        return out


def _summary_differs(a: str | None, b: str | None) -> bool:
    """Summaries are often trimmed or re-cut by feeds: only a change of a fifth of the words counts."""
    x, y = set(tokens(_norm(a))), set(tokens(_norm(b)))
    if not x or not y:
        return False
    return len(x & y) / len(x | y) < 0.8
