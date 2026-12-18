import asyncio
import json
import os
import tempfile
import time
from datetime import datetime, timedelta, timezone

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

import httpx  # noqa: E402

from counterpoint import app as appmod  # noqa: E402
from counterpoint import investigate as inv  # noqa: E402

TODAY = datetime.now(timezone.utc).date()


def _rss(items, edition=""):
    body = "".join(f"""<item><title>{t} - {outlet}</title><link>https://news.google.com/rss/articles/{edition}{i}</link>
        <guid>g{i}-{t}</guid><pubDate>{d}</pubDate><source url="{site}">{outlet}</source></item>"""
                   for i, (t, outlet, site, d) in enumerate(items))
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>Google</title>{body}</channel></rss>'


def handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    day = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%a, %d %b %Y 10:00:00 GMT")
    if "news.google.com" in url:
        if "gl=FR" in url:
            return httpx.Response(200, text=_rss([
                ("Lactalis : rappel massif de lait infantile", "Le Monde", "https://www.lemonde.fr", day),
                ("Rappel Lactalis, les familles inquiètes", "Mediapart", "https://www.mediapart.fr", day),
                ("Lactalis rappel football", "Foot Mag", "https://foot.example", day),
            ], "fr"))
        if "gl=US" in url:
            return httpx.Response(200, text=_rss([
                ("Lactalis baby formula recall widens", "Reuters", "https://www.reuters.com", day)], "us"))
        return httpx.Response(200, text=_rss([]))
    if "gdeltproject" in url:
        seen = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y%m%dT%H%M%SZ")
        return httpx.Response(200, json={"articles": [
            {"url": "https://www.lemonde.fr/a/lactalis", "title": "Lactalis : rappel massif de lait infantile",
             "seendate": seen, "domain": "lemonde.fr", "language": "French", "sourcecountry": "France"},
            {"url": "https://www.spiegel.de/lactalis", "title": "Lactalis ruft Babymilch zurück",
             "seendate": seen, "domain": "spiegel.de", "language": "German", "sourcecountry": "Germany"},
        ]})
    if "wikipedia.org/w/api.php" in url:
        return httpx.Response(200, json={"query": {"search": [{"title": "Lactalis"}]}})
    if "wikipedia.org/api/rest_v1" in url:
        return httpx.Response(200, json={"title": "Lactalis", "extract": "Lactalis est un groupe laitier."})
    return httpx.Response(404)


def test_query_building():
    q = inv.google_query('Lactalis "lait infantile"', "", "salmonelle contamination", "foot", "2026-12-01", "2026-12-10")
    assert q.startswith('Lactalis "lait infantile" (salmonelle OR contamination) -foot after:2026-12-01')
    assert q.endswith("before:2026-12-11")
    p = inv.clean_params({"all": "UE Lactalis", "any": "a OR"})
    assert inv.gdelt_query(p) == "Lactalis"            # GDELT rejects words under 3 letters
    assert len(inv.windows("2026-01-01", "2026-12-31")) == inv.GOOGLE_WINDOWS
    assert inv.windows("2026-12-10", "2026-12-12") == [("2026-12-10", "2026-12-12")]
    assert inv.detect_countries({"all": "Zelensky Kiev", "any": "", "exact": ""}, "FR") == ["UA"]


def test_investigation_run(monkeypatch):
    monkeypatch.setattr(inv, "make_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(inv, "GDELT_PAUSE", 0)

    class FakeTranslator:
        enabled = True
        last_error = None

        async def translate(self, texts, target, source=None):
            table = {"Lactalis baby formula recall widens": "Le rappel de lait infantile Lactalis s'étend",
                     "Lactalis ruft Babymilch zurück": "Lactalis rappelle du lait infantile",
                     "recall": "rappel"}
            return [table.get(x) for x in texts]

    p = inv.clean_params({"all": "Lactalis", "none": "football", "countries": ["US", "DE"], "auto_countries": False,
                          "date_from": (TODAY - timedelta(days=5)).isoformat(), "lang": "fr"})
    run = inv.Investigation(appmod.engine, FakeTranslator(), p)
    res = asyncio.run(run.run())
    titles = [a["title"] for a in res["articles"]]
    assert "Lactalis rappel football" not in titles                         # exclusion enforced
    assert titles.count("Lactalis : rappel massif de lait infantile") == 1  # Google + GDELT duplicate merged
    merged = next(a for a in res["articles"] if a["title"].startswith("Lactalis : rappel"))
    assert merged["url"] == "https://www.lemonde.fr/a/lactalis" and set(merged["engines"]) >= {"gdelt", "google:FR"}, (res["steps"], [(a["title"], a["engines"]) for a in res["articles"]])
    assert merged["source_id"] == "lemonde" and merged["group"] == "mainstream"
    spiegel = next(a for a in res["articles"] if a["domain"] == "spiegel.de")
    assert spiegel["group"] == "foreign" and spiegel["country"] == "DE" and spiegel["title_tr"]
    mp = next(a for a in res["articles"] if a["source_name"] == "Mediapart")
    assert mp["group"] == "independent"
    assert res["context"]["title"] == "Lactalis"
    assert any(len(e["articles"]) >= 2 for e in res["events"])
    assert sum(sum(d[g] for g in inv.GROUPS) for d in res["timeline"]) == len(res["articles"])
    assert {s["key"] for s in res["steps"]} >= {"local", "google-FR", "google-US", "google-DE", "gdelt", "wikipedia"}


def test_jobs_api(monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(inv, "make_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(inv, "GDELT_PAUSE", 0)
    appmod.engine.update_settings({"translator": {"engine": "none"}})
    with TestClient(appmod.app) as client:
        assert client.post("/api/investigations", json={"all": " "}).status_code == 400
        r = client.post("/api/investigations", json={"all": "Lactalis", "foreign": False, "name": "Test"})
        inv_id = r.json()["id"]
        for _ in range(50):
            data = client.get(f"/api/investigations/{inv_id}").json()
            if data["status"] != "running":
                break
            time.sleep(0.1)
        assert data["status"] == "done", data
        assert data["name"] == "Test" and data["articles"]
        lst = client.get("/api/investigations").json()
        assert lst[0]["id"] == inv_id and lst[0]["kept"] == len(data["articles"])
        client.put(f"/api/investigations/{inv_id}", json={"name": "Renamed"})
        assert client.get(f"/api/investigations/{inv_id}").json()["name"] == "Renamed"
        client.delete(f"/api/investigations/{inv_id}")
        assert client.get(f"/api/investigations/{inv_id}").status_code == 404


def test_reader_refuses_home_network():
    from fastapi.testclient import TestClient
    client = TestClient(appmod.app)
    assert client.get("/api/read", params={"url": "http://192.168.3.91:8080/"}).status_code == 400
    assert client.get("/api/read", params={"url": "http://localhost:8780/api/status"}).status_code == 400
    assert client.get("/api/read", params={"url": "file:///etc/passwd"}).status_code == 400


def test_translator_settings_and_cache(monkeypatch):
    from fastapi.testclient import TestClient
    client = TestClient(appmod.app)
    r = client.put("/api/admin/translator", json={"engine": "deepl", "key": "secret:fx"}).json()
    assert r["engine"] == "deepl" and r["has_key"] and r["key"] == ""
    assert client.put("/api/admin/translator", json={"engine": "deepl", "key": ""}).json()["has_key"]   # kept
    exported = client.get("/api/admin/export").json()
    assert exported["settings"]["translator"]["key"] == ""
    client.put("/api/admin/translator", json={"engine": "libretranslate", "clear_key": True})

    calls = []

    async def fake_call(texts, source, target):
        calls.append(list(texts))
        return ["fr:" + x for x in texts]

    tr = appmod.translator
    monkeypatch.setattr(tr, "_call", fake_call)
    out = asyncio.run(tr.translate(["hello", "world", "hello"], "fr", "en"))
    assert out == ["fr:hello", "fr:world", "fr:hello"] and calls == [["hello", "world"]]
    assert asyncio.run(tr.translate(["hello"], "fr", "en")) == ["fr:hello"] and len(calls) == 1   # cached
    assert asyncio.run(tr.translate(["bonjour"], "fr", "fr")) == [None]                          # same language
    appmod.engine.update_settings({"translator": {"engine": "none"}})
    assert json.dumps(client.get("/api/status").json()["translator"]) == '"none"'


def test_home_country_setting():
    from fastapi.testclient import TestClient
    client = TestClient(appmod.app)
    assert client.put("/api/settings", json={"country": "France"}).status_code == 400
    try:
        assert client.put("/api/settings", json={"country": "be"}).json()["country"] == "BE"
        on = {s["id"] for s in client.get("/api/sources").json() if s["enabled"]}
        assert "lemonde" in on and "propublica" not in on   # French-language outlet on, US outlet off
        assert appmod.engine._zone_filter("national")[1] == ["BE"]
        codes = {c["code"]: c["sources"] for c in client.get("/api/countries").json()}
        assert codes["FR"] > 50 and codes["TN"] == 2
    finally:
        client.put("/api/settings", json={"country": "FR"})


def test_trust_and_sort():
    from fastapi.testclient import TestClient
    client = TestClient(appmod.app)
    eng = appmod.engine
    now = time.time()
    for i, sid in enumerate(("lemonde", "mediapart", "lefigaro")):
        eng.db.execute("INSERT OR IGNORE INTO articles(source_id, feed_url, guid, url, title, summary, published, fetched,"
                       " scope, country) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (sid, "f", f"sort-{sid}", f"https://ex.org/{sid}", f"Titre {sid}", "", now - i * 60, now, "national", "FR"))
    assert client.patch("/api/sources/lefigaro", json={"trust": 7}).status_code == 400
    assert client.patch("/api/sources/lefigaro", json={"trust": 5}).json()["trust"] == 5
    by_trust = [a["source_id"] for a in client.get("/api/articles", params={"sort": "trust", "q": "Titre"}).json()]
    assert by_trust[0] == "lefigaro"
    by_score = client.get("/api/articles", params={"sort": "independence", "q": "Titre"}).json()
    scores = [a["score"] or 0 for a in by_score]
    assert scores == sorted(scores, reverse=True)
    high = client.get("/api/articles", params={"min_score": 80, "q": "Titre"}).json()
    assert all(a["score"] >= 80 for a in high) and "lemonde" not in {a["source_id"] for a in high}
    assert client.patch("/api/sources/lefigaro", json={"trust": 0}).json()["trust"] is None
