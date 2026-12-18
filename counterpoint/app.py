"""HTTP API and web interface."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .abroad import seen_from_abroad
from .core import Engine
from .fetcher import discover
from .geo import distance_km
from .text import fold

log = logging.getLogger("counterpoint")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")

DATA_DIR = Path(os.environ.get("COUNTERPOINT_DATA", "./data"))
STATIC = Path(__file__).parent / "static"
I18N = Path(__file__).parent / "i18n"

engine = Engine(DATA_DIR)


async def _scheduler():
    while True:
        try:
            result = await engine.refresh()
            log.info("refresh: %s", result)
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


# -- reference --------------------------------------------------------------------------
@app.get("/api/status")
def status():
    return {"version": __version__, **engine.status()}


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
    return engine.update_settings(patch)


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
             camp: str | None = None, q: str | None = None, limit: int = 60, offset: int = 0):
    return engine.articles(zone=zone, theme=theme, source=source, camp=camp, q=q,
                           limit=min(limit, 200), offset=offset)


@app.get("/api/topics")
def topics(zone: str | None = None, theme: str | None = None, limit: int = 20):
    return engine.topics(zone=zone, theme=theme, limit=min(limit, 60))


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
    return await seen_from_abroad(topic_id, t["mainstream"] + t["independent"])


@app.post("/api/refresh")
async def refresh():
    return await engine.refresh()


# -- favorites --------------------------------------------------------------------------
@app.get("/api/favorites")
def favorites():
    ids = [r["article_id"] for r in engine.db.query("SELECT article_id FROM favorites ORDER BY added DESC")]
    if not ids:
        return []
    rows = engine.db.query(f"SELECT * FROM articles WHERE id IN ({','.join('?' * len(ids))})", ids)
    return engine._post_filter(rows, None, None)


@app.post("/api/favorites/{article_id}")
def add_favorite(article_id: int):
    engine.db.execute("INSERT OR IGNORE INTO favorites(article_id, added) VALUES(?, ?)", (article_id, time.time()))
    return {"ok": True}


@app.delete("/api/favorites/{article_id}")
def del_favorite(article_id: int):
    engine.db.execute("DELETE FROM favorites WHERE article_id=?", (article_id,))
    return {"ok": True}


# -- web interface ----------------------------------------------------------------------
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


def main():
    import uvicorn
    uvicorn.run(app, host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8780")))


if __name__ == "__main__":
    main()
