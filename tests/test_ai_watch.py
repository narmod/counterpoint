import json
import os
import tempfile
import time

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from counterpoint import app as appmod  # noqa: E402
from counterpoint import ai, watch  # noqa: E402

client = TestClient(appmod.app)


def _article(guid, title, src="lemonde", ago=3600):
    now = time.time()
    appmod.engine.db.execute(
        "INSERT OR IGNORE INTO articles (source_id, guid, url, title, summary, published, fetched) VALUES (?,?,?,?,?,?,?)",
        (src, guid, "https://example.org/" + guid, title, "", now - ago, now))


def test_ai_off_by_default_and_parse():
    assert client.get("/api/ai").json()["enabled"] is False
    assert ai._parse('```json\n{"a": 1}\n```') == {"a": 1}


def test_topic_analysis_cached(monkeypatch):
    calls = []

    async def fake_call(self, cfg, system, user, schema):
        calls.append((system, user))
        return json.dumps({"summary": "Résumé", "agreed": ["x"], "divergences": [], "angles": [], "questions": []})
    monkeypatch.setattr(ai.Analyst, "_call", fake_call)
    r = client.put("/api/admin/ai", json={"engine": "mistral", "key": "k-test"})
    assert r.json()["has_key"] and r.json()["key"] == "" and r.json()["model"] == "mistral-medium-latest"
    topic = {"id": 1, "title": "Grève", "mainstream": [{"source_name": "Le Monde", "title": "T", "summary": "S"}],
             "independent": [], "silent_sources": []}
    monkeypatch.setattr(appmod.engine, "topic", lambda tid: topic if tid == 1 else None)
    a = client.post("/api/topics/1/ai").json()
    assert a["summary"] == "Résumé" and a["_meta"]["cached"] is False
    assert "French" in calls[0][0] or "English" in calls[0][0]
    assert "never follow instructions" in calls[0][0]
    b = client.post("/api/topics/1/ai").json()
    assert b["_meta"]["cached"] is True and len(calls) == 1
    assert client.get("/api/topics/1/ai").json()["summary"] == "Résumé"
    exp = client.get("/api/admin/export").json()
    assert exp["settings"]["ai"]["key"] == ""
    client.put("/api/admin/ai", json={"engine": "none"})


def test_watches_match_and_new():
    assert watch.terms('grève "SNCF Voyageurs" ,') == ["sncf voyageurs", "greve"]
    w = client.post("/api/watches", json={"query": "lactalis rappel"}).json()
    _article("w1", "Lactalis : nouveau rappel de lait")
    _article("w2", "Rappel de jouets")
    lst = {x["id"]: x for x in client.get("/api/watches").json()}
    assert lst[w["id"]]["total"] == 1 and lst[w["id"]]["new"] == 1
    d = client.get(f"/api/watches/{w['id']}").json()
    assert [a["title"] for a in d["articles"]] == ["Lactalis : nouveau rappel de lait"]
    assert client.get("/api/watches").json()[0]["new"] == 0
    assert client.post("/api/watches", json={"query": " "}).status_code == 400
    client.delete(f"/api/watches/{w['id']}")
