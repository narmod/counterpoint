"""HTTP API and web interface."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi.middleware.gzip import GZipMiddleware
from fastapi import Body, Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import searx
from . import __version__
from .abroad import seen_from_abroad
from .core import DEFAULT_SETTINGS, Engine
from .scoring import default_params
from .fetcher import discover
from . import reader, sports
from .investigate import Investigations
from .translate import ENGINES as TRANSLATE_ENGINES, Translator
from .ai import ENGINES as AI_ENGINES, DEFAULT_MODELS as AI_MODELS, DEFAULT_URLS as AI_URLS, AIError, Analyst
from .watch import Watches, push as push_notifications
from .story import Stories
from . import users
from .geo import distance_km
from .text import fold

log = logging.getLogger("counterpoint")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")

DATA_DIR = Path(os.environ.get("COUNTERPOINT_DATA", "./data"))
STATIC = Path(__file__).parent / "static"
I18N = Path(__file__).parent / "i18n"

engine = Engine(DATA_DIR)
searx.ensure_settings(DATA_DIR)
translator = Translator(engine.db, lambda: engine.settings)
investigations = Investigations(engine, translator)
analyst = Analyst(engine.db, lambda: engine.settings)
watches = Watches(engine)
stories = Stories(engine)
ADMIN_PASSWORD = os.environ.get("COUNTERPOINT_ADMIN_PASSWORD", "")
USER_SETTINGS = ("language", "country", "sports", "home", "radius_km", "excluded_words", "show_paywalled")
ADVANCED_SETTINGS = ("refresh_minutes", "retention_days", "archive_months", "topic_hours", "cluster_threshold", "event_threshold",
                     "min_sources")


async def _scheduler():
    while True:
        try:
            result = await engine.refresh()
            log.info("refresh: %s", result)
            try:
                log.info("removed articles: %s", await engine.removed.check())
            except Exception:  # noqa: BLE001 - never block the refresh loop
                log.exception("removed check")
            try:
                n = await asyncio.to_thread(engine.refresh_registries)
                if n:
                    log.info("wikidata: %d outlets looked up", n)
            except Exception:  # noqa: BLE001
                log.exception("wikidata")
            try:   # warm the caches now, so the first reader after a refresh does not pay for them
                await asyncio.to_thread(lambda: (engine.sources(), engine.insight.copies(refresh=True)))
            except Exception:  # noqa: BLE001
                log.exception("cache warm-up")
            grown = stories.grow()
            if grown:
                log.info("followed stories: %s", grown)
            cfg = engine.settings.get("notify") or {}
            if cfg.get("url"):
                due = watches.due() + [{"title": s["title"], "path": f"story/{s['id']}", "articles": s["articles"]}
                                       for s in stories.notifications()]
                await push_notifications(cfg, due)
        except Exception:
            log.exception("refresh failed")
        await asyncio.sleep(max(5, int(engine.settings["refresh_minutes"])) * 60)


@asynccontextmanager
async def lifespan(_app):
    async def start():
        # Reference data (communes, owners) can take a minute to download the first time:
        # load it in the background so the interface is reachable at once.
        await asyncio.to_thread(engine.load_reference_data)
        if os.environ.get("COUNTERPOINT_NO_SCHEDULER") != "1":
            await _scheduler()

    task = asyncio.create_task(start())
    yield
    task.cancel()


app = FastAPI(title="Counterpoint", version=__version__, lifespan=lifespan)
app.add_middleware(users.UserMiddleware, db=engine.db)   # one profile per Home Assistant user
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)   # JSON lists shrink ~5x, helps a lot via HA remote access


@app.middleware("http")
async def no_stale_interface(request, call_next):
    """The interface files change with each version: make browsers check them (a 304 costs nothing)."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/") or path.endswith(".webmanifest"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# -- reference --------------------------------------------------------------------------
@app.get("/api/status")
def status():
    return {"version": __version__, **engine.status(),
            "translator": translator.config["engine"], "translator_error": translator.last_error,
            "ai": analyst.public_status()}


@app.get("/api/i18n/{lang}")
def i18n(lang: str):
    path = I18N / f"{lang}.json"
    if not path.exists() or not lang.isalpha():
        path = I18N / "en.json"
    return JSONResponse(json.loads(path.read_text("utf-8")))


@app.get("/api/languages")
def languages():
    return [p.stem for p in sorted(I18N.glob("*.json"))]


# -- settings ---------------------------------------------------------------------------
@app.get("/api/settings")
def get_settings():
    return engine.settings


@app.put("/api/settings")
def put_settings(patch: dict = Body(...)):
    if "home" in patch and patch["home"]:
        h = patch["home"]
        commune = engine.geo.find_commune(h.get("name", "")) if not h.get("lat") else None
        if commune:
            h = {"name": commune["name"], "insee": commune["insee"], "lat": commune["lat"], "lon": commune["lon"],
                 "dept": commune["dept"], "region": commune["region"]}
        h["dept_name"] = engine.geo.department_name(h.get("dept"))
        h["region_name"] = engine.geo.region_name(h.get("region"))
        patch["home"] = h
    if "sports" in patch:
        patch["sports"] = _clean_sports(patch["sports"])
    if "country" in patch:
        c = str(patch["country"] or "").upper()
        if len(c) != 2 or not c.isalpha():
            raise HTTPException(400, "country: two-letter code expected")
        patch["country"] = c
    return engine.update_settings({k: v for k, v in patch.items() if k in USER_SETTINGS})


@app.get("/api/countries")
def countries():
    """Countries the app knows: those of the catalogue (with their number of outlets) and the Google News editions."""
    from .abroad import COUNTRIES
    counts: dict[str, int] = {}
    for src in engine.sources():
        if src.get("country"):
            counts[src["country"]] = counts.get(src["country"], 0) + 1
    return [{"code": c, "sources": counts.get(c, 0)} for c in sorted(set(counts) | set(COUNTRIES))]


@app.get("/api/geo/search")
def geo_search(q: str):
    f = fold(q)
    if len(f) < 2:
        return []
    hits = []
    for key, communes in engine.geo.by_name.items():
        if key.startswith(f):
            hits += communes
    hits.sort(key=lambda c: (-c["pop"]))
    return [{**c, "dept_name": engine.geo.department_name(c["dept"])} for c in hits[:10]]


# -- sources ----------------------------------------------------------------------------
@app.get("/api/sources")
def sources():
    return engine.sources()


@app.patch("/api/sources/{source_id}")
def patch_source(source_id: str, body: dict = Body(...)):
    if source_id not in engine.source_map():
        raise HTTPException(404)
    camp = body.get("camp")
    if camp is not None and camp not in ("mainstream", "independent"):
        raise HTTPException(400, "camp must be mainstream or independent")
    trust = body.get("trust", "keep")
    if trust != "keep":
        if trust not in (None, 0, 1, 2, 3, 4, 5):
            raise HTTPException(400, "trust must be 1 to 5 (0 or null to clear)")
        engine.set_trust(source_id, trust or None)
    engine.set_source_pref(source_id, enabled=body.get("enabled"), camp=camp)
    if camp:
        engine.rebuild_topics()
    return engine.source_map()[source_id]


@app.post("/api/sources/discover")
async def discover_feeds(body: dict = Body(...)):
    url = (body.get("url") or "").strip()
    if not url:
        raise HTTPException(400, "url required")
    return await discover(url)


@app.post("/api/sources")
async def add_source(body: dict = Body(...)):
    feeds = [f for f in body.get("feeds") or [] if isinstance(f, str) and f.startswith("http")]
    if not feeds or not body.get("name"):
        raise HTTPException(400, "name and at least one feed required")
    src = engine.add_custom_source(body["name"].strip()[:60], body.get("site") or feeds[0], feeds,
                                   body.get("camp", "independent"), body.get("scope", "national"), body.get("lang"))
    asyncio.create_task(engine.refresh())
    return src


@app.delete("/api/sources/{source_id}")
def delete_source(source_id: str):
    if not engine.remove_custom_source(source_id):
        raise HTTPException(404, "only sources you added can be deleted; disable the others")
    engine.rebuild_topics()
    return {"ok": True}


# -- news -------------------------------------------------------------------------------
@app.get("/api/articles")
def articles(zone: str | None = None, theme: str | None = None, source: str | None = None,
             camp: str | None = None, q: str | None = None, limit: int = 60, offset: int = 0,
             sort: str = "date", min_score: int = 0, min_trust: int = 0):
    return engine.articles(zone=zone, theme=theme, source=source, camp=camp, q=q,
                           limit=min(limit, 200), offset=offset, sort=sort, min_score=min_score, min_trust=min_trust)


async def _read(url: str, title: str | None, public_only: bool) -> dict:
    try:
        return await reader.read(url, title, public_only=public_only)
    except reader.Unsupported:
        return {"unsupported": True, "blocks": [], "empty": True}
    except reader.Blocked:
        raise HTTPException(400, "only public web pages can be opened")
    except Exception as exc:   # network error, odd page: the reader falls back to the link
        log.info("reader failed for %s: %s", url, exc)
        return {"error": type(exc).__name__, "blocks": [], "empty": True}


async def _translate_blocks(data: dict, target: str | None, source: str | None) -> dict:
    """Adds "tr" (translation) to each text block, and title_tr, when the text is in another language."""
    if not target or not translator.enabled or (source and source.split("-")[0] == target):
        return data
    blocks = data.get("blocks") or []
    idx = [i for i, b in enumerate(blocks) if b.get("t") != "img" and b.get("text")]
    texts = [blocks[i]["text"] for i in idx]
    title = (data.get("article") or {}).get("title") or data.get("title")
    res = await translator.translate(texts + ([title] if title else []), target, source)
    if title:
        data["title_tr"] = res.pop()
    blocks = [dict(b) for b in blocks]
    for i, tr in zip(idx, res):
        if tr:
            blocks[i]["tr"] = tr
    data["blocks"] = blocks
    data["translated"] = any(b.get("tr") for b in blocks) or bool(data.get("title_tr"))
    if translator.last_error and not data["translated"]:
        data["translate_error"] = translator.last_error
    return data


@app.get("/api/articles/{article_id}/read")
async def read_article(article_id: int, translate: str | None = None):
    """The article's text, extracted from its page (only what the site shows publicly)."""
    rows = engine.db.query("SELECT * FROM articles WHERE id=?", (article_id,))
    if not rows:
        raise HTTPException(404)
    art = (engine._post_filter(rows, None, None) or rows)[0]
    cached = engine.db.query("SELECT fetched, data FROM article_text WHERE article_id=?", (article_id,))
    data = json.loads(cached[0]["data"]) if cached else None
    if not (data and data.get("v") == reader.VERSION and time.time() - cached[0]["fetched"] < 6 * 3600):
        data = await _read(art["url"], art["title"], public_only=False)
        if data.get("blocks"):
            engine.db.execute("INSERT OR REPLACE INTO article_text(article_id, fetched, data) VALUES(?,?,?)",
                              (article_id, time.time(), json.dumps(data, ensure_ascii=False)))
    blocks = data.get("blocks") or []
    src = engine.source_map().get(art["source_id"], {})
    if blocks and (src.get("paywall") == "full" or
                   (src.get("paywall") == "partial" and data.get("chars", 0) < reader.SHORT_TEXT)):
        data["partial"] = True   # paywalled outlet and very little text: the rest is behind the paywall
    # the page's own headline is shown by the app already
    if blocks and blocks[0].get("t") == "h" and fold(blocks[0]["text"]) == fold(art["title"]):
        blocks = blocks[1:]
    out = {**data, "blocks": blocks, "article": art}
    if translate:
        out = await _translate_blocks(out, translate[:5], art.get("lang") or src.get("lang"))
    return out


_url_cache: dict[str, tuple[float, dict]] = {}


@app.get("/api/read")
async def read_url(url: str, title: str | None = None, lang: str | None = None, translate: str | None = None):
    """Reader for an address found by an investigation (not in our database). Public pages only."""
    if not url.startswith(("http://", "https://")):
        raise HTTPException(400, "http(s) address required")
    hit = _url_cache.get(url)
    if hit and time.time() - hit[0] < 6 * 3600:
        data = dict(hit[1])
    else:
        data = await _read(url, title, public_only=True)
        if data.get("blocks"):
            if len(_url_cache) > 300:
                _url_cache.clear()
            _url_cache[url] = (time.time(), data)
    blocks = data.get("blocks") or []
    if blocks and title and blocks[0].get("t") == "h" and fold(blocks[0]["text"]) == fold(title):
        blocks = blocks[1:]
    out = {**data, "blocks": blocks}
    if translate:
        out = await _translate_blocks(out, translate[:5], lang)
    return out


# -- sports ---------------------------------------------------------------------------------
def _clean_sports(value) -> dict:
    value = value if isinstance(value, dict) else {}
    leagues = []
    for item in value.get("leagues") or []:
        sport, _, league = str(item).partition("/")
        try:
            sports._check(sport, league)
        except ValueError:
            continue
        if item not in leagues:
            leagues.append(item)
    teams = []
    for tm in value.get("teams") or []:
        if not isinstance(tm, dict) or not str(tm.get("id", "")).isdigit():
            continue
        try:
            sports._check(tm.get("sport", ""), tm.get("league", ""))
        except ValueError:
            continue
        teams.append({k: str(tm.get(k) or "")[:300] for k in ("sport", "league", "id", "name", "logo")})
    return {"leagues": leagues[:40], "teams": teams[:20]}


async def _sports_call(coro):
    try:
        return await coro
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:   # ESPN unreachable or changed: say so, the page shows it
        raise HTTPException(502, f"sports data unavailable ({type(exc).__name__})")


@app.get("/api/sports/leagues")
async def sports_leagues(sport: str = "soccer"):
    return await _sports_call(sports.leagues(sport))


@app.get("/api/sports/mine")
async def sports_mine():
    cfg = engine.settings.get("sports") or {}
    res = await asyncio.gather(*(sports.team(t["sport"], t["league"], t["id"]) for t in cfg.get("teams") or []),
                               return_exceptions=True)
    out = []
    for t, r in zip(cfg.get("teams") or [], res):
        out.append(r if isinstance(r, dict) else {**t, "error": type(r).__name__})
    return out


@app.get("/api/sports/{sport}/{league}/week")
async def sports_week(sport: str, league: str):
    return await _sports_call(sports.week(sport, league))


@app.get("/api/sports/{sport}/{league}/scoreboard")
async def sports_scoreboard(sport: str, league: str, day: str | None = None):
    return await _sports_call(sports.scoreboard(sport, league, day))


@app.get("/api/sports/{sport}/{league}/standings")
async def sports_standings(sport: str, league: str):
    return await _sports_call(sports.standings(sport, league))


@app.get("/api/sports/{sport}/{league}/teams")
async def sports_teams(sport: str, league: str):
    return await _sports_call(sports.teams(sport, league))


@app.get("/api/sports/{sport}/{league}/teams/{team_id}")
async def sports_team(sport: str, league: str, team_id: str):
    return await _sports_call(sports.team(sport, league, team_id))


# -- investigations -----------------------------------------------------------------------
@app.post("/api/investigations")
async def start_investigation(body: dict = Body(...)):
    try:
        inv_id = investigations.start(body, force=bool(body.get("force")))
        return {"id": inv_id, "reused": investigations.last_reused}
    except ValueError as exc:
        _bad(exc)


@app.get("/api/investigations")
def list_investigations():
    return investigations.list()


@app.get("/api/investigations/{inv_id}")
def get_investigation(inv_id: int):
    inv = investigations.get(inv_id)
    if not inv:
        raise HTTPException(404)
    return inv


@app.put("/api/investigations/{inv_id}")
def rename_investigation(inv_id: int, body: dict = Body(...)):
    investigations.rename(inv_id, body.get("name") or "")
    return {"ok": True}


@app.delete("/api/investigations/{inv_id}")
def delete_investigation(inv_id: int):
    investigations.delete(inv_id)
    return {"ok": True}


@app.get("/api/topics")
def topics(zone: str | None = None, theme: str | None = None, limit: int = 20):
    return engine.topics(zone=zone, theme=theme, limit=min(limit, 60))


@app.get("/api/blindspots")
def blindspots(zone: str | None = None, theme: str | None = None, min_outlets: int = 2):
    return engine.blindspots(zone=zone, theme=theme, min_outlets=max(1, min(min_outlets, 10)))


# -- behind the news: copies, changed headlines, outlets ---------------------------------------
def _names(rows, key="source_id"):
    smap = engine.source_map()
    for r in rows:
        s = smap.get(r[key], {})
        r["source_name"], r["camp"] = s.get("name") or r[key], s.get("camp")
    return rows


def _allowed(zone, theme):
    """Article ids that pass the zone and theme filters (None: no filter)."""
    if not zone and not theme:
        return None
    return {a["id"] for a in engine.articles(zone=zone, theme=theme, limit=1_000_000, bare=True)}


@app.get("/api/copies")
def copies(hours: int = 72, source: str | None = None, zone: str | None = None, theme: str | None = None):
    groups = engine.insight.copies(hours=max(6, min(hours, 24 * 14)))
    if source:
        groups = [g for g in groups if any(a["source_id"] == source for a in g["articles"])]
    allowed = _allowed(zone, theme)
    if allowed is not None:
        groups = [g for g in groups if any(a["id"] in allowed for a in g["articles"])]
    for g in groups:
        _names(g["articles"])
    return groups[:150]


@app.get("/api/headline-changes")
def headline_changes(source: str | None = None, limit: int = 100, zone: str | None = None, theme: str | None = None):
    rows = engine.insight.changes(source=source, limit=min(limit, 500))
    allowed = _allowed(zone, theme)
    if allowed is not None:
        rows = [r for r in rows if r["article_id"] in allowed]
    return _names(rows)


@app.get("/api/outlets")
def outlets_table():
    return engine.insight.outlets_table()


@app.get("/api/outlets/benchmark")
def outlets_benchmark():
    return engine.insight.benchmark()


@app.get("/api/sources/{source_id}/stats")
def source_stats(source_id: str):
    st = engine.insight.source_stats(source_id)
    if st is None:
        raise HTTPException(404)
    return st


# -- explore: trends, names, words, dates to come, the reader's diet ---------------------------------------
@app.get("/api/removed")
def removed(days: int = 60):
    return engine.removed.list(days=max(1, min(days, 400)))


@app.get("/api/trends")
def trends(hours: int = 24):
    return engine.explore.trends(hours=max(6, min(hours, 72)))


@app.get("/api/names")
def names(hours: int = 48):
    return engine.explore.names(hours=max(6, min(hours, 24 * 7)))


@app.get("/api/person")
def person(name: str):
    if len(name.strip()) < 3:
        raise HTTPException(400, "name")
    return engine.explore.person(name[:80])


@app.get("/api/words")
def camp_vocabulary(days: int = 7):
    return engine.explore.words(days=max(1, min(days, 30)))


@app.get("/api/agenda")
def agenda(days: int = 120):
    return engine.explore.agenda(days=max(7, min(days, 365)))


@app.post("/api/reads/{article_id}")
def record_read(article_id: int, how: str = "open"):
    return {"ok": engine.explore.record_read(article_id, how)}


@app.get("/api/diet")
def diet(days: int = 30):
    return engine.explore.diet(days=max(1, min(days, 365)))


@app.delete("/api/reads")
def clear_reads():
    engine.explore.clear_reads()
    return {"ok": True}


@app.get("/api/summary")
def news_summary(period: str = "day", zone: str | None = None, theme: str | None = None):
    hours = {"day": 24, "topics": float(engine.settings["topic_hours"])}.get(period, 24)
    return engine.summary(hours=hours, zone=zone, theme=theme)


@app.get("/api/archive")
def archive_search(q: str = "", since: str | None = None, until: str | None = None, camp: str | None = None,
                   source: str | None = None, theme: str | None = None, sort: str = "date", limit: int = 50,
                   offset: int = 0):
    """Search every headline kept (archive_months). Dates as YYYY-MM-DD."""
    def day(s, end=False):
        if not s:
            return None
        try:
            return time.mktime(time.strptime(s, "%Y-%m-%d")) + (86400 if end else 0)
        except ValueError:
            raise HTTPException(400, "date") from None
    out = engine.archive.search(q, since=day(since), until=day(until, True), camp=camp, source=source, theme=theme,
                                sort=sort, limit=max(1, min(limit, 200)), offset=max(0, offset))
    return {**out, "archive": engine.archive.status(), "months": engine.settings.get("archive_months", 12)}


@app.get("/api/topics/{topic_id}")
def topic(topic_id: int):
    t = engine.topic(topic_id)
    if not t:
        raise HTTPException(404)
    return t


@app.get("/api/topics/{topic_id}/abroad")
async def topic_abroad(topic_id: int):
    t = engine.topic(topic_id)
    if not t:
        raise HTTPException(404)
    return await seen_from_abroad(topic_id, t["mainstream"] + t["independent"], engine.country)


@app.post("/api/refresh")
async def refresh():
    return await engine.refresh()


# -- admin ------------------------------------------------------------------------------
# Optional admin password: the environment variable COUNTERPOINT_ADMIN_PASSWORD, or one chosen in Admin › Password
# (kept as a salted PBKDF2 hash in the database). Without either, the admin page is open to anyone on the network.
def _hash_password(pw: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return salt.hex() + "$" + digest.hex()


def admin_password_set() -> bool:
    return bool(ADMIN_PASSWORD or engine.db.get("admin_password_hash"))


def admin_password_ok(pw: str) -> bool:
    if ADMIN_PASSWORD:
        return hmac.compare_digest(pw.encode(), ADMIN_PASSWORD.encode())
    stored = engine.db.get("admin_password_hash")
    if not stored:
        return True
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(_hash_password(pw, bytes.fromhex(salt)), stored)


def admin_auth(x_admin_password: str = Header(default="")):
    if not admin_password_ok(x_admin_password):
        raise HTTPException(401, "admin password required")


@app.put("/api/admin/password", dependencies=[Depends(admin_auth)])
def admin_set_password(body: dict = Body(...)):
    if ADMIN_PASSWORD:
        raise HTTPException(409, "set by the COUNTERPOINT_ADMIN_PASSWORD variable")
    pw = str(body.get("password") or "")
    if not pw:
        engine.db.execute("DELETE FROM kv WHERE key='admin_password_hash'")
        return {"required": False}
    if len(pw) < 6:
        raise HTTPException(400, "6 characters at least")
    engine.db.put("admin_password_hash", _hash_password(pw))
    return {"required": True}


@app.get("/api/admin/auth")
def admin_auth_info(x_admin_password: str = Header(default="")):
    return {"required": admin_password_set(), "ok": admin_password_ok(x_admin_password),
            "from_env": bool(ADMIN_PASSWORD)}


@app.get("/api/admin/sources", dependencies=[Depends(admin_auth)])
def admin_sources():
    states = engine.feed_states()
    counts = engine.source_counts()
    out = []
    for s in engine.sources():
        feeds = [{**f, "state": states.get(f["url"])} for f in s.get("feeds") or []]
        out.append({**s, "feeds": feeds, "articles": counts.get(s["id"], 0)})
    return out


def _bad(exc: Exception):
    raise HTTPException(400, str(exc))


@app.put("/api/admin/sources/{source_id}", dependencies=[Depends(admin_auth)])
def admin_update_source(source_id: str, body: dict = Body(...)):
    try:
        src = engine.update_source(source_id, body)
    except KeyError:
        raise HTTPException(404)
    except (ValueError, TypeError) as exc:
        _bad(exc)
    engine.rebuild_topics()
    return src


@app.delete("/api/admin/sources/{source_id}/override", dependencies=[Depends(admin_auth)])
def admin_reset_source(source_id: str):
    if source_id not in engine.source_map():
        raise HTTPException(404)
    src = engine.reset_source(source_id)
    engine.rebuild_topics()
    return src


@app.post("/api/admin/sources", dependencies=[Depends(admin_auth)])
async def admin_create_source(body: dict = Body(...)):
    try:
        src = engine.create_source(body)
    except (ValueError, TypeError) as exc:
        _bad(exc)
    asyncio.create_task(engine.refresh())
    return src


@app.delete("/api/admin/sources/{source_id}", dependencies=[Depends(admin_auth)])
def admin_delete_source(source_id: str):
    if not engine.remove_custom_source(source_id):
        raise HTTPException(400, "catalogue sources cannot be deleted: disable them instead")
    engine.rebuild_topics()
    return {"ok": True}


@app.post("/api/admin/feeds/test", dependencies=[Depends(admin_auth)])
async def admin_test_feed(body: dict = Body(...)):
    url = (body.get("url") or "").strip()
    if not url:
        raise HTTPException(400, "url required")
    return await discover(url)


@app.post("/api/admin/feeds/check", dependencies=[Depends(admin_auth)])
async def admin_check_feeds():
    return await engine.check_feeds()


@app.get("/api/admin/settings", dependencies=[Depends(admin_auth)])
def admin_settings():
    s = engine.settings
    return {"values": {k: s[k] for k in ADVANCED_SETTINGS},
            "defaults": {k: DEFAULT_SETTINGS[k] for k in ADVANCED_SETTINGS},
            "scoring": engine.scoring_params, "scoring_defaults": default_params()}


@app.put("/api/admin/settings", dependencies=[Depends(admin_auth)])
def admin_put_settings(body: dict = Body(...)):
    patch = {}
    limits = {"refresh_minutes": (5, 1440), "retention_days": (1, 90), "archive_months": (1, 120),
              "topic_hours": (12, 240),
              "cluster_threshold": (0.05, 0.9), "event_threshold": (0.0, 0.9), "min_sources": (2, 10)}
    for k, (lo, hi) in limits.items():
        if k in (body.get("values") or {}):
            try:
                v = float(body["values"][k])
            except (TypeError, ValueError):
                _bad(ValueError(k))
            v = min(hi, max(lo, v))
            patch[k] = int(v) if isinstance(DEFAULT_SETTINGS[k], int) else v
    if "scoring" in body:
        patch["scoring"] = body["scoring"] or {}
    engine.update_settings(patch)
    engine.rebuild_topics()
    return admin_settings()


# -- AI analysis ---------------------------------------------------------------------------
def _lang() -> str:
    return engine.settings.get("language") or "en"


async def _analyse(kind: str, ref, material: str, refresh: bool, lang: str | None):
    try:
        return await analyst.analyse(kind, str(ref), material, (lang or _lang())[:5], refresh=refresh)
    except AIError as exc:
        raise HTTPException(503, str(exc))


@app.get("/api/ai")
def ai_status():
    return analyst.public_status()


@app.get("/api/topics/{topic_id}/ai")
def topic_ai_cached(topic_id: int):
    return analyst.cached("topic", str(topic_id)) or {}


@app.post("/api/topics/{topic_id}/ai")
async def topic_ai(topic_id: int, refresh: bool = False, lang: str | None = None):
    t = engine.topic(topic_id)
    if not t:
        raise HTTPException(404)
    return await _analyse("topic", topic_id, analyst.topic_input(t), refresh, lang)


@app.get("/api/investigations/{inv_id}/ai")
def investigation_ai_cached(inv_id: int):
    return analyst.cached("investigation", str(inv_id)) or {}


@app.post("/api/investigations/{inv_id}/ai")
async def investigation_ai(inv_id: int, refresh: bool = False, lang: str | None = None):
    inv = investigations.get(inv_id)
    if not inv or inv.get("status") == "running":
        raise HTTPException(404 if not inv else 409)
    return await _analyse("investigation", inv_id, analyst.investigation_input(inv), refresh, lang)


@app.get("/api/brief")
def brief_cached():
    return analyst.cached("brief", "today") or {}


@app.post("/api/brief")
async def brief(refresh: bool = False, lang: str | None = None):
    tops = engine.topics(limit=10)
    if not tops:
        raise HTTPException(404)
    return await _analyse("brief", "today", analyst.brief_input(tops), refresh, lang)


@app.get("/api/admin/ai", dependencies=[Depends(admin_auth)])
def admin_ai():
    cfg = analyst.config
    return {**cfg, "key": "", "has_key": bool(cfg.get("key")), "engines": AI_ENGINES, "models": AI_MODELS, "urls": AI_URLS,
            "enabled": analyst.enabled, "last_error": analyst.last_error}


@app.put("/api/admin/ai", dependencies=[Depends(admin_auth)])
def admin_put_ai(body: dict = Body(...)):
    cfg = dict(engine.settings.get("ai") or {})
    if body.get("engine") in AI_ENGINES:
        if body["engine"] != cfg.get("engine"):
            cfg["model"] = ""            # another engine: back to its default model and address unless given
            cfg["url"] = ""
        cfg["engine"] = body["engine"]
    for k in ("model", "url"):
        if k in body and body[k] is not None:
            cfg[k] = str(body[k] or "").strip()[:200]
    if body.get("key"):
        cfg["key"] = str(body["key"]).strip()[:300]
    if body.get("clear_key"):
        cfg["key"] = ""
    engine.update_settings({"ai": cfg})
    return admin_ai()


@app.get("/api/admin/ai/models", dependencies=[Depends(admin_auth)])
async def admin_ai_models():
    try:
        return {"models": await analyst.models()}
    except Exception as exc:          # a convenience list: say why it failed, never crash
        return {"models": [], "error": f"{type(exc).__name__}: {exc}"[:200]}


@app.post("/api/admin/ai/check", dependencies=[Depends(admin_auth)])
async def admin_check_ai():
    return await analyst.check()


@app.get("/api/admin/notify", dependencies=[Depends(admin_auth)])
def admin_notify():
    return {"kind": "ntfy", "url": "", "base_url": "", **(engine.settings.get("notify") or {})}


@app.put("/api/admin/notify", dependencies=[Depends(admin_auth)])
def admin_put_notify(body: dict = Body(...)):
    cfg = {"kind": body.get("kind") if body.get("kind") in ("ntfy", "json") else "ntfy"}
    for k in ("url", "base_url"):
        v = str(body.get(k) or "").strip()[:300]
        if v and not v.startswith(("http://", "https://")):
            _bad(ValueError(f"{k}: http(s) URL expected"))
        cfg[k] = v
    engine.update_settings({"notify": cfg})
    return admin_notify()


@app.post("/api/admin/notify/test", dependencies=[Depends(admin_auth)])
async def admin_test_notify():
    import httpx
    cfg = engine.settings.get("notify") or {}
    if not cfg.get("url"):
        _bad(ValueError("no notification URL"))
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            if cfg.get("kind", "ntfy") == "ntfy":
                r = await client.post(cfg["url"], content="Test".encode(), params={"title": "Counterpoint"})
            else:
                r = await client.post(cfg["url"], json={"title": "Counterpoint", "message": "Test", "count": 0})
        r.raise_for_status()
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:200]}
    return {"ok": True}


# -- followed stories ----------------------------------------------------------------------
@app.get("/api/stories")
def list_stories():
    return stories.list()


@app.post("/api/topics/{topic_id}/follow")
def follow_topic(topic_id: int):
    try:
        return stories.follow(topic_id)
    except LookupError:
        raise HTTPException(404)
    except ValueError as exc:
        _bad(exc)


@app.get("/api/topics/{topic_id}/follow")
def topic_followed(topic_id: int):
    return {"story": stories.following(topic_id)}


@app.get("/api/stories/{story_id}")
def get_story(story_id: int, seen: bool = True):
    s = stories.get(story_id, mark_seen=seen)
    if not s:
        raise HTTPException(404)
    return s


@app.put("/api/stories/{story_id}")
def update_story(story_id: int, body: dict = Body(...)):
    stories.update(body, story_id)
    return {"ok": True}


@app.delete("/api/stories/{story_id}")
def delete_story(story_id: int):
    stories.unfollow(story_id)
    return {"ok": True}


@app.get("/api/stories/{story_id}/ai")
def story_ai_cached(story_id: int):
    return analyst.cached("story", str(story_id)) or {}


@app.post("/api/stories/{story_id}/ai")
async def story_ai(story_id: int, refresh: bool = False, lang: str | None = None):
    s = stories.get(story_id, mark_seen=False)
    if not s:
        raise HTTPException(404)
    return await _analyse("story", story_id, analyst.story_input(s), refresh, lang)


# -- alerts --------------------------------------------------------------------------------
@app.get("/api/watches")
def list_watches():
    return watches.list()


@app.get("/api/watches/unread")
def watches_unread():
    return {"new": watches.unread() + stories.unread()}


@app.post("/api/watches")
def create_watch(body: dict = Body(...)):
    try:
        return watches.create(body.get("query", ""), bool(body.get("notify")))
    except ValueError as exc:
        _bad(exc)


@app.get("/api/watches/{watch_id}")
def get_watch(watch_id: int, seen: bool = True):
    w = watches.get(watch_id, mark_seen=seen)
    if not w:
        raise HTTPException(404)
    return w


@app.put("/api/watches/{watch_id}")
def update_watch(watch_id: int, body: dict = Body(...)):
    watches.update(watch_id, body)
    return {"ok": True}


@app.delete("/api/watches/{watch_id}")
def delete_watch(watch_id: int):
    watches.delete(watch_id)
    return {"ok": True}


@app.get("/api/admin/translator", dependencies=[Depends(admin_auth)])
def admin_translator():
    cfg = translator.config
    return {**cfg, "key": "", "has_key": bool(cfg.get("key")), "engines": TRANSLATE_ENGINES,
            "last_error": translator.last_error}


@app.put("/api/admin/translator", dependencies=[Depends(admin_auth)])
def admin_put_translator(body: dict = Body(...)):
    cfg = translator.config
    if body.get("engine") in TRANSLATE_ENGINES:
        cfg["engine"] = body["engine"]
    for k in ("url", "region"):
        if k in body:
            cfg[k] = str(body[k] or "").strip()[:300]
    if body.get("key"):              # an empty key field means "keep the current key"
        cfg["key"] = str(body["key"]).strip()[:300]
    if body.get("clear_key"):
        cfg["key"] = ""
    engine.update_settings({"translator": cfg})
    return admin_translator()


@app.post("/api/admin/translator/check", dependencies=[Depends(admin_auth)])
async def admin_check_translator():
    return await translator.check()


@app.post("/api/admin/rebuild", dependencies=[Depends(admin_auth)])
def admin_rebuild():
    return {"topics": engine.rebuild_topics()}


@app.get("/api/admin/export", dependencies=[Depends(admin_auth)])
def admin_export():
    return JSONResponse(engine.export_config(),
                        headers={"Content-Disposition": 'attachment; filename="counterpoint-config.json"'})


@app.post("/api/admin/import", dependencies=[Depends(admin_auth)])
def admin_import(body: dict = Body(...)):
    try:
        engine.import_config(body)
    except ValueError as exc:
        _bad(exc)
    engine.rebuild_topics()
    return {"ok": True}


# -- profiles (Home Assistant users) ----------------------------------------------------------
@app.get("/api/me")
def me():
    return users.me(engine.db)


@app.get("/api/admin/users", dependencies=[Depends(admin_auth)])
def admin_users():
    return users.list_users(engine.db)


@app.post("/api/admin/users/copy", dependencies=[Depends(admin_auth)])
def admin_users_copy(body: dict = Body(...)):
    src, dst = str(body.get("from", "")), str(body.get("to", ""))
    known = {u["id"] for u in users.list_users(engine.db)}
    if src not in known or dst not in known or src == dst:
        raise HTTPException(400, "unknown or identical profiles")
    n = users.copy_profile(engine.db, src, dst)
    engine.invalidate()
    return n


# -- favorites --------------------------------------------------------------------------
@app.get("/api/favorites")
def favorites():
    ids = [r["article_id"] for r in engine.db.query("SELECT article_id FROM favorites WHERE owner=? ORDER BY added DESC",
                                                    (users.uid(),))]
    if not ids:
        return []
    rows = engine.db.query(f"SELECT * FROM articles WHERE id IN ({','.join('?' * len(ids))})", ids)
    return engine._post_filter(rows, None, None)


@app.post("/api/favorites/{article_id}")
def add_favorite(article_id: int):
    engine.db.execute("INSERT OR IGNORE INTO favorites(owner, article_id, added) VALUES(?, ?, ?)",
                      (users.uid(), article_id, time.time()))
    return {"ok": True}


@app.delete("/api/favorites/{article_id}")
def del_favorite(article_id: int):
    engine.db.execute("DELETE FROM favorites WHERE article_id=? AND owner=?", (article_id, users.uid()))
    return {"ok": True}


# -- web interface ----------------------------------------------------------------------
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/sw.js")
def service_worker():
    """At the root so it may serve the whole app; the version renews its stored copy of the interface."""
    js = (STATIC / "sw.js").read_text("utf-8").replace("__VERSION__", __version__)
    return Response(js, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(STATIC / "favicon.ico", media_type="image/x-icon",
                        headers={"Cache-Control": "public, max-age=86400"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


def main():
    import uvicorn
    uvicorn.run(app, host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8780")))


if __name__ == "__main__":
    main()
