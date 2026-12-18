import os
import tempfile
import time

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from counterpoint import app as appmod  # noqa: E402

client = TestClient(appmod.app)


def _add(guid, src, title, summary, ago):
    now = time.time()
    appmod.engine.db.execute(
        "INSERT OR IGNORE INTO articles (source_id, guid, url, title, summary, published, fetched) VALUES (?,?,?,?,?,?,?)",
        (src, guid, "https://example.org/" + guid, title, summary, now - ago, now))


def test_follow_story_grows_and_reports():
    srcs = [s["id"] for s in appmod.engine.sources() if s["enabled"]][:3]
    text = "Zorbalia rappelle des lots de biscuits Zorbalia contaminés par la salmonelle"
    for i, src in enumerate(srcs[:2]):
        _add(f"s{i}", src, f"{text} ({i})", "Le groupe Zorbalia rappelle du biscuits Zorbalia après des cas de salmonelle.", 3600 * (i + 1))
    appmod.engine.rebuild_topics()
    tid = next(t["id"] for t in appmod.engine.topics(limit=50) if "Zorbalia" in t["title"])
    r = client.post(f"/api/topics/{tid}/follow").json()
    assert r["existing"] is False
    assert client.post(f"/api/topics/{tid}/follow").json() == {"id": r["id"], "existing": True}
    assert client.get(f"/api/topics/{tid}/follow").json()["story"] == r["id"]

    # a later article using the story's words, from a third outlet, joins it after the next refresh
    _add("s9", srcs[2], "Salmonelle : Zorbalia élargit le rappel de biscuits Zorbalia", "Nouveaux lots de biscuits Zorbalia Zorbalia rappelés.", 60)
    _add("s10", srcs[2], "Météo : un hiver doux", "Il fera doux.", 60)
    appmod.engine.rebuild_topics()
    assert appmod.stories.grow()[r["id"]] >= 1
    s = client.get(f"/api/stories/{r['id']}").json()
    titles = [a["title"] for d in s["timeline"] for a in d["articles"]]
    assert any("élargit" in x for x in titles) and not any("Météo" in x for x in titles)
    assert s["total"] == 3 and len(s["outlets"]) == 3 and s["new"] >= 1
    assert client.get("/api/stories").json()[0]["new"] == 0          # seen now
    # its articles survive the retention purge
    appmod.engine.db.execute("UPDATE articles SET published = published - 90*86400 WHERE guid='s0'")
    appmod.engine._purge()
    assert client.get(f"/api/stories/{r['id']}").json()["total"] == 3
    client.delete(f"/api/stories/{r['id']}")
    assert client.get("/api/stories").json() == []
