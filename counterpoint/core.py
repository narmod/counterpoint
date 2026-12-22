"""The engine: sources, refresh, classification, topics."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path

import yaml

from . import cluster as clustering
from . import users
from .classify import themes_for
from .db import DB
from .fetcher import fetch_many
from .archive import Archive
from .explore import Explore
from .removed import Removed
from .insight import Insight, wire_of
from .geo import Gazetteer, distance_km
from .ownership import Ownership
from .registries import StateMedia, Wikidata
from .scoring import merge_params, score_source
from .summarize import digest
from .abroad import google_edition, home_language

log = logging.getLogger(__name__)
CATALOGUE_DIR = Path(__file__).parent / "data" / "sources"   # one file per country: fr.yaml, be.yaml…


def load_catalogue(folder: Path = CATALOGUE_DIR) -> list[dict]:
    out = []
    for f in sorted(folder.glob("*.yaml")):
        out += yaml.safe_load(f.read_text("utf-8")) or []
    return out

DEFAULT_SETTINGS = {
    "language": "en",
    "country": "FR",           # the reader's country: "national" news, foreign press and default sources follow it
    "home": None,              # {"name", "insee", "lat", "lon", "dept", "region"}
    "radius_km": 20,
    "refresh_minutes": 20,
    "retention_days": 7,
    "archive_months": 12,      # headlines kept for search after the articles are purged (see archive.py)
    "excluded_words": [],
    "show_paywalled": True,
    # advanced (admin page)
    "topic_hours": 72,           # how far back topics are built
    "cluster_threshold": clustering.THRESHOLD,
    "event_threshold": clustering.EVENT_THRESHOLD,
    "min_sources": 2,            # a topic needs at least this many different outlets
    "scoring": {},               # overrides of the independence scale (see scoring.default_params)
    "searx_url": "",             # SearXNG for investigations; empty = http://searxng:8080 (see searx.py)
    "translator": {},            # {"engine", "url", "key", "region"}, see translate.py
    "ai": {},                    # {"engine", "model", "key", "url"}, see ai.py (off by default)
    "notify": {},                # {"kind": "ntfy"|"json", "url", "base_url"}: alert notifications, see watch.py
    "sports": {"leagues": ["soccer/fra.1"], "teams": []},   # followed competitions and teams
}

# Fields of a source the admin page can change.
EDITABLE = ("name", "site", "country", "lang", "camp", "scope", "region", "dept", "paywall", "default",
            "ownership_name", "ownership", "funding", "feeds", "notes")
CAMPS = ("mainstream", "independent")
SCOPES = ("local", "regional", "national", "international")
PAYWALLS = ("none", "partial", "full", "unknown")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "source"


class Engine:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.db = DB(data_dir / "counterpoint.db")
        self.db.on_put = lambda key: self.invalidate()
        self.geo = Gazetteer(data_dir / "cache")
        self.ownership = Ownership(data_dir / "cache")
        self.state_media = StateMedia(data_dir / "cache")
        self.wikidata = Wikidata(data_dir / "cache")
        self.catalogue = load_catalogue()
        self.last_refresh = 0.0
        self.refreshing = False
        self.last_skipped = 0
        self.insight = Insight(self)
        self.archive = Archive(self)
        self.explore = Explore(self)
        self.removed = Removed(self)

    def load_reference_data(self) -> None:
        self.geo.load()
        self.ownership.load()
        self.state_media.load()
        self.wikidata.load()
        self.invalidate()

    def refresh_registries(self) -> int:
        """Wikidata: look up the owners of outlets the French dataset does not know, a few small batches per
        run, each outlet once a month. Blocking (run it in a thread)."""
        todo = [s for s in self.catalogue + (self.db.get("custom_sources") or [])
                if not (s.get("ownership_name") and self.ownership.owners(s["ownership_name"]))]
        n = self.wikidata.refresh(todo)
        if n:
            self.invalidate()
        return n

    # -- settings ---------------------------------------------------------------------
    @property
    def settings(self) -> dict:
        return {**DEFAULT_SETTINGS, **(self.db.get("settings") or {})}

    def update_settings(self, patch: dict) -> dict:
        s = self.settings
        for k, v in patch.items():
            if k in DEFAULT_SETTINGS:
                s[k] = v
        self.db.put("settings", s)
        return s

    # -- sources ----------------------------------------------------------------------
    def sources(self) -> list[dict]:
        # computing owners and scores for ~100 outlets is not free: keep the result until something changes
        cached = getattr(self, "_sources_cache", None)
        if cached and time.time() - cached[0] < 3600:   # invalidate() clears it on every change
            out = cached[1]
        else:
            out = self._build_sources()
            self._sources_cache = (time.time(), out)
        user = users.uid()
        if not user:
            return [dict(s) for s in out]
        stars = (self.db.get("user_trust") or {}).get(user) or {}
        return [{**s, "trust": stars.get(s["id"])} for s in out]

    def invalidate(self) -> None:
        self._sources_cache = None

    def _build_sources(self) -> list[dict]:
        prefs = self.db.get("source_prefs") or {}
        custom = self.db.get("custom_sources") or []
        overrides = self.db.get("source_overrides") or {}
        params = self.scoring_params
        home = self.settings.get("country") or "FR"
        home_lang = home_language(home)
        out = []
        for src in self.catalogue + custom:
            s = dict(src)
            if s["id"] in overrides:
                s.update(overrides[s["id"]])
                s["overridden"] = True
            p = prefs.get(s["id"], {})
            s["enabled"] = p.get("enabled", s.get("default", False) and self._near_home(s, home, home_lang))
            s["camp"] = p.get("camp", s.get("camp", "independent"))
            s["trust"] = p.get("trust")
            s["custom"] = src in custom
            owners = self.ownership.owners(s["ownership_name"]) if s.get("ownership_name") else None
            if not owners:
                owners = self.wikidata.owners(s)
            s["owners"] = owners
            smm = self.state_media.match(s)
            s["state_media"] = {k: smm[k] for k in ("id", "entity", "class", "url", "year")} if smm else None
            s["independence"] = score_source(s, owners, params)
            out.append(s)
        return out

    @staticmethod
    def _near_home(s: dict, home: str, home_lang: str) -> bool:
        """Sources on by default: those of the reader's country, in the reader's language, or international."""
        return (not s.get("country") or s["country"] == home or s.get("lang") == home_lang
                or s.get("scope") == "international")

    @property
    def country(self) -> str:
        return self.settings.get("country") or "FR"

    def source_map(self) -> dict[str, dict]:
        return {s["id"]: s for s in self.sources()}

    def set_source_pref(self, source_id: str, **values) -> None:
        prefs = self.db.get("source_prefs") or {}
        prefs.setdefault(source_id, {}).update({k: v for k, v in values.items() if v is not None})
        self.db.put("source_prefs", prefs)

    def set_trust(self, source_id: str, trust: int | None) -> None:
        """The reader's own trust in an outlet, 1 to 5 stars (None: no opinion). One set per profile."""
        user = users.uid()
        if user:
            all_ = self.db.get("user_trust") or {}
            mine = all_.setdefault(user, {})
            if trust:
                mine[source_id] = int(trust)
            else:
                mine.pop(source_id, None)
            self.db.put("user_trust", all_)
            return
        prefs = self.db.get("source_prefs") or {}
        p = prefs.setdefault(source_id, {})
        if trust:
            p["trust"] = int(trust)
        else:
            p.pop("trust", None)
        self.db.put("source_prefs", prefs)

    def add_custom_source(self, name: str, site: str, feeds: list[str], camp: str, scope: str,
                          lang: str | None) -> dict:
        custom = self.db.get("custom_sources") or []
        ids = {s["id"] for s in self.catalogue + custom}
        sid, n = slug(name), 2
        while sid in ids:
            sid, n = f"{slug(name)}-{n}", n + 1
        home = self.settings.get("home") or {}
        src = {"id": sid, "name": name, "site": site, "country": self.country, "lang": lang,
               "camp": camp, "scope": scope, "paywall": "unknown", "default": True,
               "region": home.get("region") if scope in ("local", "regional") else None,
               "dept": home.get("dept") if scope == "local" else None,
               "funding": {"model": "unknown"}, "feeds": [{"url": u, "checked": True} for u in feeds]}
        custom.append(src)
        self.db.put("custom_sources", custom)
        return src

    def remove_custom_source(self, source_id: str) -> bool:
        custom = self.db.get("custom_sources") or []
        kept = [s for s in custom if s["id"] != source_id]
        self.db.put("custom_sources", kept)
        self.db.execute("DELETE FROM articles WHERE source_id=?", (source_id,))
        return len(kept) != len(custom)

    # -- admin ------------------------------------------------------------------------
    @property
    def scoring_params(self) -> dict:
        return merge_params(self.settings.get("scoring"))

    @staticmethod
    def clean_source(data: dict) -> dict:
        """Validate what the admin form sends; unknown fields are dropped."""
        out = {k: data[k] for k in EDITABLE if k in data}
        if "name" in out:
            out["name"] = str(out["name"]).strip()[:80]
            if not out["name"]:
                raise ValueError("name required")
        if out.get("camp") not in (None, *CAMPS):
            raise ValueError("camp")
        if out.get("scope") not in (None, *SCOPES):
            raise ValueError("scope")
        if out.get("paywall") not in (None, *PAYWALLS):
            raise ValueError("paywall")
        if "feeds" in out:
            feeds = []
            for f in out["feeds"] or []:
                f = {"url": f} if isinstance(f, str) else dict(f)
                url = str(f.get("url") or "").strip()
                if not url.startswith(("http://", "https://")):
                    continue
                feeds.append({k: v for k, v in {"url": url, "theme": f.get("theme") or None,
                                                "scope": f.get("scope") or None}.items() if v})
            out["feeds"] = feeds
        if "funding" in out:
            fd = dict(out["funding"] or {})
            fd = {k: v for k, v in fd.items() if v not in (None, "", {})}
            if isinstance(fd.get("press_aid_eur"), str):
                fd["press_aid_eur"] = float(fd["press_aid_eur"] or 0)
            out["funding"] = fd
        for k in ("region", "dept", "country", "lang", "ownership_name", "notes", "site"):
            if k in out and isinstance(out[k], str):
                out[k] = out[k].strip() or None
        return out

    def update_source(self, source_id: str, data: dict) -> dict:
        data = self.clean_source(data)
        custom = self.db.get("custom_sources") or []
        for c in custom:
            if c["id"] == source_id:
                c.update(data)
                self.db.put("custom_sources", custom)
                break
        else:
            if not any(c["id"] == source_id for c in self.catalogue):
                raise KeyError(source_id)
            overrides = self.db.get("source_overrides") or {}
            overrides.setdefault(source_id, {}).update(data)
            self.db.put("source_overrides", overrides)
        if "camp" in data:   # the camp chosen in the admin page wins over the reader's old choice
            prefs = self.db.get("source_prefs") or {}
            prefs.get(source_id, {}).pop("camp", None)
            self.db.put("source_prefs", prefs)
        return self.source_map()[source_id]

    def reset_source(self, source_id: str) -> dict:
        overrides = self.db.get("source_overrides") or {}
        overrides.pop(source_id, None)
        self.db.put("source_overrides", overrides)
        return self.source_map()[source_id]

    def create_source(self, data: dict) -> dict:
        data = self.clean_source(data)
        if not data.get("name"):
            raise ValueError("name required")
        custom = self.db.get("custom_sources") or []
        ids = {s["id"] for s in self.catalogue + custom}
        sid, n = slug(data["name"]), 2
        while sid in ids:
            sid, n = f"{slug(data['name'])}-{n}", n + 1
        src = {"id": sid, "camp": "independent", "scope": "national", "paywall": "unknown", "default": True,
               "funding": {"model": "unknown"}, "feeds": [], **data}
        custom.append(src)
        self.db.put("custom_sources", custom)
        return self.source_map()[sid]

    async def check_feeds(self) -> dict:
        """Read every feed of every source, enabled or not, and record whether it works.

        Articles are not stored and cache headers are not kept, so a disabled source stays out of
        the news and the next normal refresh still gets everything."""
        feeds = [{**f, "source_id": s["id"]} for s in self.sources() for f in s.get("feeds") or []]
        results = await fetch_many(feeds, {})
        now, ok = time.time(), 0
        for res in results:
            if res.get("error"):
                self.db.execute("INSERT INTO feed_state(url, last_error) VALUES(?, ?) "
                                "ON CONFLICT(url) DO UPDATE SET last_error=excluded.last_error", (res["url"], res["error"]))
            else:
                ok += 1
                self.db.execute("INSERT INTO feed_state(url, last_ok, last_error, last_count) VALUES(?,?,NULL,?) "
                                "ON CONFLICT(url) DO UPDATE SET last_ok=excluded.last_ok, last_error=NULL, "
                                "last_count=excluded.last_count", (res["url"], now, len(res.get("items") or [])))
        return {"feeds": len(feeds), "ok": ok, "errors": len(feeds) - ok}

    def feed_states(self) -> dict[str, dict]:
        return {r["url"]: r for r in self.db.query("SELECT url, last_ok, last_error, last_count FROM feed_state")}

    def source_counts(self) -> dict[str, int]:
        rows = self.db.query("SELECT source_id, COUNT(*) AS n FROM articles GROUP BY source_id")
        return {r["source_id"]: r["n"] for r in rows}

    def export_config(self) -> dict:
        settings = dict(self.settings)
        for k in ("translator", "ai"):   # never put a key in a file that may be shared
            if settings.get(k):
                settings[k] = {**settings[k], "key": ""}
        return {"counterpoint_config": 1, "settings": settings,
                "source_prefs": self.db.get("source_prefs") or {},
                "source_overrides": self.db.get("source_overrides") or {},
                "custom_sources": self.db.get("custom_sources") or []}

    def import_config(self, cfg: dict) -> None:
        if cfg.get("counterpoint_config") != 1:
            raise ValueError("not a Counterpoint configuration file")
        settings = {k: v for k, v in (cfg.get("settings") or {}).items() if k in DEFAULT_SETTINGS}
        for k in ("translator", "ai"):
            cur = settings.get(k)
            if isinstance(cur, dict) and not cur.get("key"):   # exports carry no key: keep the one in place
                cur["key"] = (self.settings.get(k) or {}).get("key", "")
        self.db.put("settings", {**DEFAULT_SETTINGS, **settings})
        for key in ("source_prefs", "source_overrides", "custom_sources"):
            if key in cfg:
                self.db.put(key, cfg[key])

    def _home_feeds(self) -> list[dict]:
        """Google News searches for the home town: catches small local news no outlet syndicates."""
        home = self.settings.get("home")
        if not home:
            return []
        q = f'"{home["name"]}"'
        hl, gl, ceid = google_edition(self.country)
        url = "https://news.google.com/rss/search?q=" + q.replace(" ", "+") + f"&hl={hl}&gl={gl}&ceid={ceid}"
        return [{"url": url, "source_id": "googlenews-local", "scope": "local"}]

    # -- refresh ----------------------------------------------------------------------
    async def refresh(self) -> dict:
        if self.refreshing:
            return {"status": "already running"}
        self.refreshing = True
        try:
            return await self._refresh()
        finally:
            self.refreshing = False

    async def _refresh(self) -> dict:
        sources = [s for s in self.sources() if s["enabled"]]
        feeds = []
        for s in sources:
            for f in s.get("feeds") or []:
                feeds.append({**f, "source_id": s["id"]})
        feeds += self._home_feeds()
        state = {r["url"]: r for r in self.db.query("SELECT * FROM feed_state")}
        now = time.time()
        # feeds that rarely change, or whose site asked us to slow down, wait for their turn
        due = [f for f in feeds if (state.get(f["url"]) or {}).get("next_at") is None or state[f["url"]]["next_at"] <= now]
        self.last_skipped = len(feeds) - len(due)
        feeds_all, feeds = feeds, due
        results = await fetch_many(feeds, state)
        # storing, locating and grouping take CPU time: keep the web server answering meanwhile
        return await asyncio.to_thread(self._ingest, results, feeds_all, sources, state)

    def _ingest(self, results: list[dict], feeds: list[dict], sources: list[dict], state: dict) -> dict:
        smap = {s["id"]: s for s in sources}
        smap["googlenews-local"] = {"id": "googlenews-local", "name": "Google News", "scope": "local",
                                    "country": self.country, "lang": home_language(self.country),
                                    "camp": "mainstream"}
        new, errors = 0, 0
        now = time.time()
        cycle = max(5, int(self.settings.get("refresh_minutes") or 20)) * 60
        for res in results:
            url = res["url"]
            st = state.get(url) or {}
            if res.get("error"):
                errors += 1
                fails = (st.get("fails") or 0) + 1
                if res.get("status") in (403, 429, 503):      # the site refuses: leave it alone, longer each time
                    wait = max(res.get("retry_after") or 0, min(86400, 1800 * 2 ** (fails - 1)))
                else:
                    wait = min(6 * 3600, cycle * 2 ** (fails - 1))
                self.db.execute("INSERT INTO feed_state(url, last_error, fails, next_at) VALUES(?, ?, ?, ?) "
                                "ON CONFLICT(url) DO UPDATE SET last_error=excluded.last_error, fails=excluded.fails, "
                                "next_at=excluded.next_at", (url, res["error"], fails, now + wait - 60))
                continue
            if res.get("not_modified"):
                quiet = (st.get("quiet") or 0) + 1
                self.db.execute("UPDATE feed_state SET quiet=?, fails=0, next_at=? WHERE url=?",
                                (quiet, now + cycle * (min(6, 1 + quiet // 3) - 1), url))
                continue
            src = smap[res["feed"]["source_id"]]
            added = self._store(res["items"], src, res["feed"], res["meta"])
            new += added
            # a feed with nothing new for a while is read less often (at most every 6 refreshes); news resets it
            quiet = 0 if added else (st.get("quiet") or 0) + 1
            self.db.execute("INSERT INTO feed_state(url, quiet, fails, next_at) VALUES(?, ?, 0, ?) "
                            "ON CONFLICT(url) DO UPDATE SET quiet=excluded.quiet, fails=0, next_at=excluded.next_at",
                            (url, quiet, now + cycle * (min(6, 1 + quiet // 3) - 1)))
            self.db.execute(
                "INSERT INTO feed_state(url, etag, modified, last_ok, last_error, last_count) VALUES(?,?,?,?,NULL,?) "
                "ON CONFLICT(url) DO UPDATE SET etag=excluded.etag, modified=excluded.modified, "
                "last_ok=excluded.last_ok, last_error=NULL, last_count=excluded.last_count",
                (url, res.get("etag"), res.get("modified"), now, len(res["items"])))
        current = {f["url"] for f in feeds} | {f["url"] for s in self.sources() for f in s.get("feeds") or []}
        for old in set(state) - current:   # feeds removed or replaced: forget their old errors
            self.db.execute("DELETE FROM feed_state WHERE url=?", (old,))
        self._purge()
        self.rebuild_topics()
        self.last_refresh = now
        return {"feeds": len(feeds), "fetched": len(results), "new_articles": new, "errors": errors}

    def _store(self, items: list[dict], src: dict, feed: dict, meta: dict) -> int:
        home = self.settings.get("home")
        try:   # an item already known with another headline: keep the old one (see insight.py)
            self.insight.record_changes(src["id"], items)
        except Exception:  # noqa: BLE001 - never lose new articles because of this
            log.exception("headline changes")
        rows = []
        for it in items:
            scope = feed.get("scope") or src.get("scope") or "national"
            text = it["title"] + ". " + (it["summary"] or "")
            place = None
            if scope in ("local", "regional") and home and self.geo.by_name:
                place = self.geo.locate(text, home, prefer_region=src.get("region"))
            rows.append((
                src["id"], feed["url"], it["guid"], it["url"], it["title"], it["summary"], it["image"], it["author"],
                it["published"], time.time(), src.get("lang") or meta.get("lang"),
                json.dumps(themes_for(it["title"], it["summary"], feed.get("theme"))),
                scope, src.get("country"),
                place["region"] if place else src.get("region"),
                place["dept"] if place else src.get("dept"),
                place["name"] if place else None,
                place["lat"] if place else None,
                place["lon"] if place else None,
            ))
        before = self.db.query("SELECT COUNT(*) AS n FROM articles")[0]["n"]
        self.db.executemany(
            "INSERT OR IGNORE INTO articles(source_id, feed_url, guid, url, title, summary, image, author, published,"
            " fetched, lang, themes, scope, country, region, dept, commune, lat, lon)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        try:
            self.archive.add([{"source_id": r[0], "guid": r[2], "url": r[3], "title": r[4], "summary": r[5],
                               "published": r[8], "themes": r[11], "scope": r[12], "region": r[14], "dept": r[15],
                               "commune": r[16]} for r in rows])
        except Exception:  # noqa: BLE001 - the archive must never block new articles
            log.exception("archive")
        return self.db.query("SELECT COUNT(*) AS n FROM articles")[0]["n"] - before

    def _purge(self) -> None:
        limit = time.time() - self.settings["retention_days"] * 86400
        # followed stories keep their articles as long as they are followed (see story.py)
        self.db.execute("CREATE TABLE IF NOT EXISTS story_articles (story_id INTEGER, article_id INTEGER, added REAL, "
                        "how TEXT, PRIMARY KEY (story_id, article_id))")
        self.db.execute("DELETE FROM articles WHERE published < ? AND id NOT IN (SELECT article_id FROM favorites) "
                        "AND id NOT IN (SELECT article_id FROM story_articles)", (limit,))
        self.db.execute("DELETE FROM article_text WHERE article_id NOT IN (SELECT id FROM articles)")
        self.db.execute("DELETE FROM title_changes WHERE article_id NOT IN (SELECT id FROM articles)")
        try:
            self.archive.purge(int(self.settings.get("archive_months", 12)))
            self.removed.purge(int(self.settings.get("archive_months", 12)))
        except Exception:  # noqa: BLE001
            log.exception("archive purge")

    # -- topics -----------------------------------------------------------------------
    def rebuild_topics(self) -> int:
        st = self.settings
        since = time.time() - float(st["topic_hours"]) * 3600
        smap = self.source_map()
        smap.setdefault("googlenews-local", {"camp": "mainstream"})
        arts = self.db.query("SELECT id, source_id, title, summary, published, themes FROM articles "
                             "WHERE published >= ?", (since,))
        topics = clustering.cluster(arts, threshold=float(st["cluster_threshold"]),
                                    event_threshold=float(st["event_threshold"]))
        by_id = {a["id"]: a for a in arts}
        self.db.execute("UPDATE articles SET topic_id=NULL")
        self.db.execute("DELETE FROM topics")
        kept = 0
        for t in topics:
            if len(t.sources) < max(2, int(st["min_sources"])):
                continue
            members = [dict(by_id[i], camp=smap.get(by_id[i]["source_id"], {}).get("camp")) for i in t.article_ids]
            tid = min(t.article_ids)
            camps = [m["camp"] for m in members]
            theme_count: dict[str, int] = {}
            for m in members:
                for th in json.loads(m["themes"] or "[]"):
                    theme_count[th] = theme_count.get(th, 0) + 1
            themes = [k for k, v in sorted(theme_count.items(), key=lambda kv: -kv[1]) if v * 3 >= len(members)][:2]
            lead = max(members, key=lambda m: (m["camp"] == "mainstream", len(m["summary"] or "")))
            self.db.execute(
                "INSERT INTO topics(id, title, first_ts, last_ts, article_count, source_count, mainstream_count,"
                " independent_count, themes, terms, digest) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (tid, lead["title"], t.first_ts, t.last_ts, len(members), len(t.sources),
                 camps.count("mainstream"), camps.count("independent"), json.dumps(themes),
                 json.dumps(clustering.top_terms(t)), json.dumps(digest(members), ensure_ascii=False)))
            self.db.executemany("UPDATE articles SET topic_id=? WHERE id=?", [(tid, i) for i in t.article_ids])
            kept += 1
        return kept

    # -- queries ----------------------------------------------------------------------
    def _zone_filter(self, zone: str | None) -> tuple[str, list]:
        home = self.settings.get("home") or {}
        if zone == "department" and home.get("dept"):
            return "dept = ?", [home["dept"]]
        if zone == "region" and home.get("region"):
            return "region = ?", [home["region"]]
        if zone == "national":
            return "scope IN ('national', 'regional', 'local') AND (country = ? OR country IS NULL)", [self.country]
        if zone == "international":
            return "scope = 'international'", []
        if zone == "around":
            return "lat IS NOT NULL", []
        return "1=1", []

    def articles(self, zone=None, theme=None, source=None, camp=None, q=None, topic=None,
                 limit=60, offset=0, sort="date", min_score=0, min_trust=0, bare=False) -> list[dict]:
        """bare=True: filtered rows without the card details (marks, wire, favourites), for callers that only
        need ids. Otherwise only the returned page is enriched, not every matching row."""
        where, params = self._zone_filter(zone)
        sql = f"SELECT * FROM articles WHERE {where}"
        enabled = [s["id"] for s in self.sources() if s["enabled"]] + ["googlenews-local"]
        sql += f" AND source_id IN ({','.join('?' * len(enabled))})"
        params += enabled
        if theme:
            sql += " AND themes LIKE ?"
            params.append(f'%"{theme}"%')
        if source:
            sql += " AND source_id = ?"
            params.append(source)
        if topic:
            sql += " AND topic_id = ?"
            params.append(topic)
        if q:
            sql += " AND (title LIKE ? OR summary LIKE ?)"
            params += [f"%{q}%", f"%{q}%"]
        sql += " ORDER BY published DESC"
        rows = self.db.query(sql, params)
        rows = self._filter(rows, zone, camp)
        if min_score:
            rows = [r for r in rows if (r.get("score") or 0) >= min_score]
        if min_trust:
            rows = [r for r in rows if (r.get("trust") or 0) >= min_trust]
        if sort == "independence":    # most independent outlets first, newest first within an outlet score
            rows.sort(key=lambda r: (-(r.get("score") or 0), -r["published"]))
        elif sort == "trust":         # the reader's stars first (unrated outlets last), then newest
            rows.sort(key=lambda r: (-(r.get("trust") or 0), -r["published"]))
        page = rows[offset: offset + limit]
        return page if bare else self._enrich(page)

    def _post_filter(self, rows: list[dict], zone: str | None, camp: str | None) -> list[dict]:
        """Filter, then add the card details."""
        return self._enrich(self._filter(rows, zone, camp))

    def _filter(self, rows: list[dict], zone: str | None, camp: str | None) -> list[dict]:
        """Reader filters (camp, excluded words, paywall, distance) and the cheap fields they need."""
        s = self.settings
        home = s.get("home") or {}
        smap = self.source_map()
        excluded = [w.lower() for w in s.get("excluded_words") or [] if w]
        out = []
        for r in rows:
            src = smap.get(r["source_id"], {"camp": "mainstream", "name": "Google News"})
            if camp and src.get("camp") != camp:
                continue
            if excluded and any(w in (r["title"] + " " + (r["summary"] or "")).lower() for w in excluded):
                continue
            if not s.get("show_paywalled", True) and src.get("paywall") == "full":
                continue
            if r["lat"] is not None and home.get("lat") is not None:
                r["distance_km"] = round(distance_km(home["lat"], home["lon"], r["lat"], r["lon"]), 1)
            if zone == "around" and r.get("distance_km", 1e9) > s["radius_km"]:
                continue
            r["camp"] = src.get("camp")
            r["source_name"] = src.get("name")
            r["paywall"] = src.get("paywall")
            r["score"] = (src.get("independence") or {}).get("score")
            r["trust"] = src.get("trust")
            out.append(r)
        return out

    def _enrich(self, rows: list[dict]) -> list[dict]:
        """Details shown on article cards: themes, favourite, wire credit, copy and headline marks."""
        if not rows:
            return rows
        favs = {r["article_id"] for r in self.db.query("SELECT article_id FROM favorites WHERE owner=?", (users.uid(),))}
        try:
            copies, changed_ids = self.insight.marks()
        except Exception:  # noqa: BLE001 - the marks are a bonus, never block a list
            log.exception("article marks")
            copies, changed_ids = {}, set()
        removed_ids = self.removed.ids()
        for r in rows:
            if isinstance(r.get("themes"), str) or r.get("themes") is None:
                r["themes"] = json.loads(r["themes"] or "[]")
            r["favorite"] = r["id"] in favs
            r["wire"] = wire_of(r)
            if r["id"] in copies:
                r["copy"] = copies[r["id"]]
            if r["id"] in changed_ids:
                r["headline_changed"] = True
            if r["id"] in removed_ids:
                r["removed"] = True
        return rows

    def topics(self, zone=None, theme=None, limit=20) -> list[dict]:
        rows = self.db.query("SELECT * FROM topics")
        allowed = None
        if zone or theme:
            allowed = {a["topic_id"] for a in self.articles(zone=zone, theme=theme, limit=100000, bare=True) if a["topic_id"]}
        now = time.time()
        out = []
        for t in rows:
            if allowed is not None and t["id"] not in allowed:
                continue
            for k in ("themes", "terms", "digest"):
                t[k] = json.loads(t[k]) if t[k] else None
            age_h = (now - t["last_ts"]) / 3600
            t["rank"] = (t["source_count"] * 2 + t["article_count"]
                         + (3 if t["mainstream_count"] and t["independent_count"] else 0)) / (1 + age_h / 12)
            out.append(t)
        out.sort(key=lambda t: -t["rank"])
        out = out[:limit]
        smap = self.source_map()
        for t in out:
            rows = self.db.query("SELECT id, source_id, title, url, published FROM articles WHERE topic_id=? "
                                 "ORDER BY published DESC", (t["id"],))
            preview = {"mainstream": [], "independent": []}
            for r in rows:
                src = smap.get(r["source_id"], {"camp": "mainstream", "name": "Google News"})
                side = preview.get(src.get("camp"))
                if side is not None and len(side) < 2 and r["title"] != t["title"]:
                    side.append({**r, "source_name": src.get("name")})
            t["preview"] = preview
        return out

    def blindspots(self, zone=None, theme=None, min_outlets=2, limit=40) -> dict:
        """Stories covered by one camp only: what mainstream outlets talk about and independents ignore, and
        the reverse. Counted in distinct outlets, so one outlet posting five times is still one voice."""
        smap = self.source_map()
        outlets: dict[int, dict[str, set]] = {}
        for r in self.db.query("SELECT topic_id, source_id FROM articles WHERE topic_id IS NOT NULL"):
            camp = smap.get(r["source_id"], {"camp": "mainstream"}).get("camp")
            if camp in ("mainstream", "independent"):
                outlets.setdefault(r["topic_id"], {"mainstream": set(), "independent": set()})[camp].add(r["source_id"])
        enabled = {c: sorted((s for s in self.sources() if s["enabled"] and s.get("camp") == c
                              and s.get("scope") in ("national", "international")),
                             key=lambda s: (not s.get("default"), s.get("name") or ""))
                   for c in ("mainstream", "independent")}
        out = {"mainstream": [], "independent": []}
        for t in self.topics(zone=zone, theme=theme, limit=100000):
            o = outlets.get(t["id"])
            if not o:
                continue
            for side, other in (("mainstream", "independent"), ("independent", "mainstream")):
                if len(o[side]) >= min_outlets and not o[other]:
                    out[side].append({
                        "id": t["id"], "title": t["title"], "themes": t["themes"], "last_ts": t["last_ts"],
                        "article_count": t["article_count"], "outlets": len(o[side]),
                        "names": sorted(smap.get(i, {}).get("name") or i for i in o[side])[:8],
                        "summary": ((t.get("digest") or {}).get("summary") or [{}])[0].get("text"),
                        # a few outlets of the other camp that said nothing (all of them did, by definition)
                        "silent": [x["name"] for x in enabled[other]][:6],
                    })
        for side in out:
            out[side].sort(key=lambda x: (-x["outlets"], -x["last_ts"]))
            out[side] = out[side][:limit]
        out["enabled"] = {c: len(v) for c, v in enabled.items()}
        return out

    def summary(self, hours: float = 24, zone=None, theme=None) -> dict:
        """The news in brief, without AI: the main stories of the period, then theme by theme, with the most
        representative sentence of each story (TextRank, see summarize.py) and who covered it."""
        since = time.time() - hours * 3600
        tops = [t for t in self.topics(zone=zone, theme=theme, limit=100000) if t["last_ts"] >= since]

        def brief(t, sentences=1):
            d = t.get("digest") or {}
            return {"id": t["id"], "title": t["title"], "themes": t["themes"] or [], "sources": t["source_count"],
                    "articles": t["article_count"], "mainstream": t["mainstream_count"],
                    "independent": t["independent_count"], "last_ts": t["last_ts"],
                    "text": [x.get("text") for x in (d.get("summary") or [])[:sentences] if x.get("text")],
                    "facts": (d.get("shared") or {}).get("names", [])[:5] if isinstance(d.get("shared"), dict) else []}
        main = [brief(t, 2) for t in tops[:5]]
        shown = {t["id"] for t in main}
        sections: dict[str, list] = {}
        for t in tops:
            if t["id"] in shown or not t["themes"]:
                continue
            lst = sections.setdefault(t["themes"][0], [])
            if len(lst) < 4:
                lst.append(brief(t))
                shown.add(t["id"])
        order = sorted(sections, key=lambda k: -sum(x["sources"] for x in sections[k]))
        local = []
        if not zone and (self.settings.get("home") or {}).get("lat") is not None:
            local = [brief(t) for t in self.topics(zone="around", limit=6) if t["last_ts"] >= since][:3]
        n = self.db.query("SELECT COUNT(*) AS n, COUNT(DISTINCT source_id) AS s FROM articles WHERE published >= ?",
                          (since,))[0]
        return {"hours": hours, "generated": time.time(), "main": main,
                "sections": [{"theme": k, "topics": sections[k]} for k in order], "local": local,
                "counts": {"articles": n["n"], "outlets": n["s"], "topics": len(tops)}}

    def topic(self, topic_id: int) -> dict | None:
        rows = self.db.query("SELECT * FROM topics WHERE id=?", (topic_id,))
        if not rows:
            return None
        t = rows[0]
        for k in ("themes", "terms", "digest"):
            t[k] = json.loads(t[k]) if t[k] else None
        arts = self.articles(topic=topic_id, limit=500)
        t["mainstream"] = [a for a in arts if a["camp"] == "mainstream"]
        t["independent"] = [a for a in arts if a["camp"] == "independent"]
        covered = {a["source_id"] for a in arts}
        t["silent_sources"] = [s["name"] for s in self.sources() if s["enabled"] and s["id"] not in covered
                               and s.get("scope") in ("national", "international")][:12]
        return t

    def status(self) -> dict:
        feeds = self.db.query("SELECT * FROM feed_state")
        return {
            "last_refresh": self.last_refresh,
            "refreshing": self.refreshing,
            "articles": self.db.query("SELECT COUNT(*) AS n FROM articles")[0]["n"],
            "topics": self.db.query("SELECT COUNT(*) AS n FROM topics")[0]["n"],
            "feeds_ok": sum(1 for f in feeds if not f["last_error"]),
            "feeds_error": [{"url": f["url"], "error": f["last_error"]} for f in feeds if f["last_error"]],
            "communes_loaded": len(self.geo.by_name),
            "ownership_loaded": bool(self.ownership.parents),
        }
