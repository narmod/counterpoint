import os
import sqlite3
import tempfile
import time
from pathlib import Path

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from counterpoint import app as appmod  # noqa: E402
from counterpoint.db import DB  # noqa: E402

client = TestClient(appmod.app)
engine = appmod.engine
ANNE = {"X-Remote-User-Id": "a1b2c3", "X-Remote-User-Name": "anne", "X-Remote-User-Display-Name": "Anne"}
BOB = {"X-Remote-User-Id": "d4e5f6", "X-Remote-User-Name": "bob"}


def _article():
    rows = engine.db.query("SELECT id FROM articles LIMIT 1")
    if rows:
        return rows[0]["id"]
    sm = engine.source_map()
    sid = next(s for s, v in sm.items() if v.get("enabled"))
    engine._store([{"guid": "prof-1", "url": "https://x/p1", "image": None, "author": None,
                    "title": "Profil test", "summary": "", "published": time.time()}], sm[sid], {"url": "x"}, {})
    return engine.db.query("SELECT id FROM articles LIMIT 1")[0]["id"]


def test_old_favorites_are_migrated():
    path = Path(tempfile.mkdtemp()) / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE favorites (article_id INTEGER PRIMARY KEY, added REAL)")
    c.execute("INSERT INTO favorites VALUES (7, 1.0)")
    c.commit()
    c.close()
    db = DB(path)
    assert db.query("SELECT owner, article_id FROM favorites") == [{"owner": "", "article_id": 7}]


def test_me():
    assert client.get("/api/me").json()["ha"] is False
    me = client.get("/api/me", headers=ANNE).json()
    assert me == {"id": "a1b2c3", "name": "anne", "display": "Anne", "ha": True}
    assert client.get("/api/me", headers={"X-Remote-User-Id": "bad id; drop"}).json()["id"] == ""


def test_favorites_per_profile():
    aid = _article()
    client.post(f"/api/favorites/{aid}", headers=ANNE)
    assert [a["id"] for a in client.get("/api/favorites", headers=ANNE).json()] == [aid]
    assert client.get("/api/favorites", headers=BOB).json() == []
    assert aid not in [a["id"] for a in client.get("/api/favorites").json()]
    client.delete(f"/api/favorites/{aid}", headers=ANNE)
    assert client.get("/api/favorites", headers=ANNE).json() == []


def test_reads_watches_stars_per_profile():
    aid = _article()
    client.post(f"/api/reads/{aid}", headers=ANNE)
    assert client.get("/api/diet", headers=ANNE).json()["reads"] == 1
    assert client.get("/api/diet", headers=BOB).json()["reads"] == 0
    w = client.post("/api/watches", json={"query": "zorbania"}, headers=ANNE).json()
    assert [x["id"] for x in client.get("/api/watches", headers=ANNE).json()] == [w["id"]]
    assert client.get("/api/watches", headers=BOB).json() == []
    assert client.get(f"/api/watches/{w['id']}", headers=BOB).status_code == 404
    client.delete(f"/api/watches/{w['id']}", headers=BOB)          # not Bob's: ignored
    assert len(client.get("/api/watches", headers=ANNE).json()) == 1
    sid = next(s["id"] for s in engine.sources() if s.get("enabled"))
    assert client.patch(f"/api/sources/{sid}", json={"trust": 4}, headers=ANNE).status_code == 200
    stars = {s["id"]: s.get("trust") for s in client.get("/api/sources", headers=ANNE).json()}
    assert stars[sid] == 4
    assert {s["id"]: s.get("trust") for s in client.get("/api/sources", headers=BOB).json()}[sid] is None


def test_copy_profile():
    if appmod.ADMIN_PASSWORD or engine.db.get("admin_password_hash"):
        return
    aid = _article()
    client.post(f"/api/favorites/{aid}")                           # default (home network) profile
    client.get("/api/me", headers=BOB)
    ids = [u["id"] for u in client.get("/api/admin/users").json()]
    assert "" in ids and "d4e5f6" in ids
    n = client.post("/api/admin/users/copy", json={"from": "", "to": "d4e5f6"}).json()
    assert n["favorites"] >= 1
    assert aid in [a["id"] for a in client.get("/api/favorites", headers=BOB).json()]
    assert client.post("/api/admin/users/copy", json={"from": "", "to": "nobody"}).status_code == 400


def test_outlets_benchmark():
    _article()
    rows = client.get("/api/outlets/benchmark").json()
    assert rows and {"name", "owner", "funding", "score", "articles", "removed", "coverage", "enabled"} <= set(rows[0])
    assert not any(r["id"].startswith("googlenews") for r in rows)
    assert len(rows) > len([r for r in rows if r["enabled"]]) > 0
