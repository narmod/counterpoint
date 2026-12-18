"""Followed stories: a topic kept over days and weeks, even after it leaves the front page.

Topics are rebuilt from the last hours at every refresh, so their ids do not last. A followed story keeps
its own list of articles. After every refresh it takes in:
- every current topic that shares an article with it (the story continues, even under new words);
- recent articles that contain enough of its core words (it comes back after a pause).
Its page shows the timeline day by day, what changed (names that appear), and which outlets still cover it.
"""
from __future__ import annotations

import json
import logging
import time
from collections import Counter, defaultdict

from . import users
from .text import fold, proper_nouns, stem, tokens

log = logging.getLogger(__name__)
MAX_STORIES = 30
CORE_MATCH = 3          # core words an article must contain to join without a shared topic
LOOKBACK_DAYS = 3       # how far back a new article may be published to join
SILENT_DAYS = 3


def _toks(a: dict) -> set[str]:
    return set(tokens(f"{a.get('title') or ''} {a.get('summary') or ''}"))


class Stories:
    def __init__(self, engine):
        self.engine = engine
        self.db = engine.db
        self.db.execute("CREATE TABLE IF NOT EXISTS stories (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, "
                        "created REAL, core TEXT, seen_ts REAL, notify INTEGER DEFAULT 0, notified_ts REAL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS story_articles (story_id INTEGER, article_id INTEGER, added REAL, "
                        "how TEXT, PRIMARY KEY (story_id, article_id))")
        users.ensure_owner(self.db, "stories")

    # -- follow / unfollow ----------------------------------------------------------------------
    def follow(self, topic_id: int) -> dict:
        t = self.engine.topic(topic_id)
        if not t:
            raise LookupError("unknown topic")
        if self.db.query("SELECT COUNT(*) AS n FROM stories WHERE owner=?", (users.uid(),))[0]["n"] >= MAX_STORIES:
            raise ValueError("too many followed stories")
        arts = t["mainstream"] + t["independent"]
        known = self._story_of(a["id"] for a in arts)
        if known:
            return {"id": known, "existing": True}
        core = list(t.get("terms") or [])[:8]
        now = time.time()
        sid = self.db.execute("INSERT INTO stories (title, created, core, seen_ts, notified_ts, owner) VALUES (?,?,?,?,?,?)",
                              (t["title"], now, json.dumps(core), now, now, users.uid())).lastrowid
        self._add(sid, [a["id"] for a in arts], "topic", now)
        return {"id": sid, "existing": False}

    def _story_of(self, ids) -> int | None:
        ids = list(ids)
        if not ids:
            return None
        rows = self.db.query("SELECT sa.story_id FROM story_articles sa JOIN stories s ON s.id = sa.story_id "
                             f"WHERE s.owner=? AND sa.article_id IN ({','.join('?' * len(ids))}) LIMIT 1",
                             [users.uid(), *ids])
        return rows[0]["story_id"] if rows else None

    def _add(self, sid: int, ids: list[int], how: str, now: float) -> int:
        before = self.db.query("SELECT COUNT(*) AS n FROM story_articles WHERE story_id=?", (sid,))[0]["n"]
        self.db.executemany("INSERT OR IGNORE INTO story_articles (story_id, article_id, added, how) VALUES (?,?,?,?)",
                            [(sid, i, now, how) for i in ids])
        return self.db.query("SELECT COUNT(*) AS n FROM story_articles WHERE story_id=?", (sid,))[0]["n"] - before

    def _mine(self, sid: int) -> bool:
        return bool(self.db.query("SELECT id FROM stories WHERE id=? AND owner=?", (sid, users.uid())))

    def update(self, body: dict, sid: int) -> None:
        if not self._mine(sid):
            return
        if "notify" in body:
            self.db.execute("UPDATE stories SET notify=? WHERE id=?", (int(bool(body["notify"])), sid))
        if body.get("title"):
            self.db.execute("UPDATE stories SET title=? WHERE id=?", (str(body["title"]).strip()[:200], sid))

    def unfollow(self, sid: int) -> None:
        if not self._mine(sid):
            return
        self.db.execute("DELETE FROM story_articles WHERE story_id=?", (sid,))
        self.db.execute("DELETE FROM stories WHERE id=?", (sid,))

    def following(self, topic_id: int) -> int | None:
        ids = [r["id"] for r in self.db.query("SELECT id FROM articles WHERE topic_id=?", (topic_id,))]
        return self._story_of(ids)

    # -- after each refresh -----------------------------------------------------------------------
    def grow(self) -> dict:
        """Take in the new articles of every followed story. Returns {story_id: added}."""
        stories = self.db.query("SELECT * FROM stories")
        if not stories:
            return {}
        now = time.time()
        recent = self.db.query("SELECT id, title, summary, topic_id FROM articles WHERE published >= ?",
                               (now - LOOKBACK_DAYS * 86400,))
        by_topic = defaultdict(list)
        for a in recent:
            if a["topic_id"]:
                by_topic[a["topic_id"]].append(a["id"])
        out = {}
        for s in stories:
            mine = {r["article_id"] for r in self.db.query("SELECT article_id FROM story_articles WHERE story_id=?",
                                                           (s["id"],))}
            add_topic = [i for ids in by_topic.values() if mine.intersection(ids) for i in ids if i not in mine]
            core = set(json.loads(s["core"] or "[]"))
            need = min(CORE_MATCH, max(2, len(core) // 2))
            add_words = [a["id"] for a in recent if a["id"] not in mine and a["id"] not in add_topic
                         and core and len(core & _toks(a)) >= need]
            n = self._add(s["id"], add_topic, "topic", now) + self._add(s["id"], add_words, "words", now)
            if n:
                out[s["id"]] = n
        return out

    # -- reading ----------------------------------------------------------------------------------
    def _articles(self, sid: int) -> list[dict]:
        rows = self.db.query("SELECT a.*, sa.added, sa.how FROM story_articles sa JOIN articles a ON a.id = sa.article_id "
                             "WHERE sa.story_id=? ORDER BY a.published", (sid,))
        smap = self.engine.source_map()
        for r in rows:
            src = smap.get(r["source_id"], {"camp": "mainstream", "name": "Google News"})
            r["camp"], r["source_name"] = src.get("camp"), src.get("name")
        return rows

    def list(self) -> list[dict]:
        out = []
        for s in self.db.query("SELECT * FROM stories WHERE owner=? ORDER BY created DESC", (users.uid(),)):
            arts = self._articles(s["id"])
            out.append({"id": s["id"], "title": s["title"], "notify": bool(s["notify"]), "total": len(arts),
                        "new": sum(1 for a in arts if a["added"] > (s["seen_ts"] or 0)),
                        "last_ts": arts[-1]["published"] if arts else s["created"],
                        "outlets": len({a["source_id"] for a in arts})})
        return out

    def unread(self) -> int:
        return sum(s["new"] for s in self.list())

    def get(self, sid: int, mark_seen: bool = True) -> dict | None:
        rows = self.db.query("SELECT * FROM stories WHERE id=? AND owner=?", (sid, users.uid()))
        if not rows:
            return None
        s = rows[0]
        arts = self._articles(sid)
        seen = s["seen_ts"] or 0
        days: dict[str, list] = defaultdict(list)
        for a in arts:
            a["is_new"] = a["added"] > seen
            days[time.strftime("%Y-%m-%d", time.localtime(a["published"]))].append(a)

        # names that appear on a given day for the first time: what changed
        met: set[str] = set()
        timeline = []
        for day in sorted(days):
            counts: Counter = Counter()
            label: dict[str, str] = {}
            for a in days[day]:
                for noun in set(proper_nouns(f"{a['title']}. {a.get('summary') or ''}")):
                    key = stem(fold(noun))
                    counts[key] += 1
                    label.setdefault(key, noun)
            fresh = [label[k] for k, c in counts.most_common() if k not in met and (c >= 2 or not met)][:6]
            met.update(counts)
            items = sorted(days[day], key=lambda a: -a["published"])
            camps = Counter(a["camp"] for a in items)
            timeline.append({"day": day, "count": len(items), "mainstream": camps.get("mainstream", 0),
                             "independent": camps.get("independent", 0), "new_names": fresh,
                             "articles": [{k: a[k] for k in ("id", "title", "url", "published", "source_name", "camp",
                                                             "source_id", "is_new", "image")} for a in items]})

        # who still covers it
        now = time.time()
        outlets = {}
        for a in arts:
            o = outlets.setdefault(a["source_id"], {"source_id": a["source_id"], "name": a["source_name"],
                                                    "camp": a["camp"], "count": 0, "first": a["published"]})
            o["count"] += 1
            o["last"] = a["published"]
        active = bool(arts) and now - arts[-1]["published"] < SILENT_DAYS * 86400
        for o in outlets.values():
            o["silent_days"] = int((now - o["last"]) // 86400)
            o["status"] = "active" if o["silent_days"] < SILENT_DAYS else ("dropped" if active else "quiet")
        if mark_seen:
            self.db.execute("UPDATE stories SET seen_ts=? WHERE id=?", (now, sid))
        return {"id": sid, "title": s["title"], "created": s["created"], "notify": bool(s["notify"]),
                "core": json.loads(s["core"] or "[]"), "total": len(arts), "active": active,
                "first_ts": arts[0]["published"] if arts else None, "last_ts": arts[-1]["published"] if arts else None,
                "new": sum(1 for a in arts if a["is_new"]),
                "timeline": timeline[::-1],
                "outlets": sorted(outlets.values(), key=lambda o: (o["status"] != "active", -o["count"]))}

    def notifications(self) -> list[dict]:
        """Stories with notifications on and new articles since the last push (marked as pushed)."""
        out, now = [], time.time()
        for s in self.db.query("SELECT * FROM stories WHERE notify=1"):
            fresh = [a for a in self._articles(s["id"]) if a["added"] > (s["notified_ts"] or 0)]
            self.db.execute("UPDATE stories SET notified_ts=? WHERE id=?", (now, s["id"]))
            if fresh:
                out.append({"id": s["id"], "title": s["title"], "articles": fresh})
        return out
