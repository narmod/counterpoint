import os
import tempfile

os.environ["COUNTERPOINT_DATA"] = tempfile.mkdtemp()
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from counterpoint import app as appmod  # noqa: E402

client = TestClient(appmod.app)


def test_edit_reset_source():
    r = client.put("/api/admin/sources/mediapart", json={"name": "Mediapart (test)", "camp": "mainstream",
                                                         "feeds": [{"url": "https://example.org/rss", "theme": "politics"},
                                                                   {"url": "not a url"}]})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["name"] == "Mediapart (test)" and s["camp"] == "mainstream" and s["overridden"]
    assert s["feeds"] == [{"url": "https://example.org/rss", "theme": "politics"}]
    s = client.delete("/api/admin/sources/mediapart/override").json()
    assert s["name"] == "Mediapart" and not s.get("overridden")


def test_create_and_delete_source():
    s = client.post("/api/admin/sources", json={"name": "Mon journal", "scope": "local", "dept": "38",
                                                "feeds": ["https://example.org/feed"]}).json()
    assert s["custom"] and s["dept"] == "38"
    assert client.put(f"/api/admin/sources/{s['id']}", json={"camp": "bogus"}).status_code == 400
    assert client.delete(f"/api/admin/sources/{s['id']}").json() == {"ok": True}
    assert client.delete("/api/admin/sources/lemonde").status_code == 400


def test_scale_changes_scores():
    before = {s["id"]: s["independence"]["score"] for s in client.get("/api/sources").json()}
    client.put("/api/admin/settings", json={"scoring": {"model_base": {"reader_funded": 20}}})
    after = {s["id"]: s["independence"]["score"] for s in client.get("/api/sources").json()}
    client.put("/api/admin/settings", json={"scoring": {}})
    assert after["mediapart"] < before["mediapart"]
    assert all(after[k] <= before[k] for k in before)


def test_advanced_settings_are_clamped_and_not_public():
    cfg = client.put("/api/admin/settings", json={"values": {"refresh_minutes": 1, "cluster_threshold": 0.4}}).json()
    assert cfg["values"]["refresh_minutes"] == 5 and cfg["values"]["cluster_threshold"] == 0.4
    client.put("/api/settings", json={"refresh_minutes": 999, "radius_km": 30})
    s = client.get("/api/settings").json()
    assert s["refresh_minutes"] == 5 and s["radius_km"] == 30


def test_export_import():
    cfg = client.get("/api/admin/export").json()
    assert cfg["counterpoint_config"] == 1
    assert client.post("/api/admin/import", json={"foo": 1}).status_code == 400
    assert client.post("/api/admin/import", json=cfg).json() == {"ok": True}


def test_password(monkeypatch):
    monkeypatch.setattr(appmod, "ADMIN_PASSWORD", "secret")
    assert client.get("/api/admin/sources").status_code == 401
    assert client.get("/api/admin/auth").json() == {"required": True, "ok": False}
    assert client.get("/api/admin/sources", headers={"X-Admin-Password": "secret"}).status_code == 200
