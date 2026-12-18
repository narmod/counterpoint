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
    assert client.get("/api/admin/auth").json() == {"required": True, "ok": False, "from_env": True}
    assert client.get("/api/admin/sources", headers={"X-Admin-Password": "secret"}).status_code == 200


SAMPLE = """<html><head><title>Budget voté</title><meta name="author" content="Jeanne Martin"></head><body>
<nav>Accueil Politique Sport</nav><article><h1>Budget voté</h1>
<p>Premier paragraphe de l'article, assez long pour être gardé par l'extracteur, sur le vote du budget à l'Assemblée.</p>
<h2>Les réactions</h2><p>Deuxième paragraphe avec <b>du gras</b> et un <a href="/x">lien</a>.</p>
<img src="/photo.jpg" alt="Hémicycle"><script>alert(1)</script>
<p>Troisième paragraphe, la suite des débats et le calendrier pour la suite de la session parlementaire.</p>
</article><footer>Mentions légales</footer></body></html>"""


def test_reader_extracts_plain_blocks():
    from counterpoint.reader import extract
    r = extract(SAMPLE, "https://example.org/a")
    kinds = [b["t"] for b in r["blocks"]]
    assert "p" in kinds and "h" in kinds
    assert all("<" not in b.get("text", "") for b in r["blocks"])
    assert not any("alert" in b.get("text", "") for b in r["blocks"])
    assert any(b.get("src") == "https://example.org/photo.jpg" for b in r["blocks"])
    assert r["author"] == "Jeanne Martin" and not r["partial"]


def test_read_endpoint(monkeypatch):
    from counterpoint import reader
    eng = appmod.engine
    eng.db.execute("INSERT INTO articles(source_id, feed_url, guid, url, title, summary, published, fetched, scope)"
                   " VALUES('lemonde','f','g1','https://example.org/a','Budget voté','résumé',1,1,'national')")
    aid = eng.db.query("SELECT id FROM articles WHERE guid='g1'")[0]["id"]

    async def fake_read(url, title=None, public_only=False):
        return reader.extract(SAMPLE, url, title)
    monkeypatch.setattr(reader, "read", fake_read)
    r = client.get(f"/api/articles/{aid}/read").json()
    assert r["article"]["id"] == aid and r["blocks"][0]["t"] == "p"   # headline repeated by the page is dropped


def test_reader_drops_page_furniture():
    from counterpoint.reader import extract
    junk = """<html><body><form><p>Civilité</p><p>Madame Monsieur</p><p>Adresse e-mail</p><p>Mot de passe</p></form>
    <p>En cliquant sur « J’accepte », les cookies et technologies similaires seront déposés.</p>
    <article><h1>Séisme au large du Japon</h1>
    <p>Un puissant tremblement de terre a frappé vendredi la côte est du Japon, sans faire de victime selon les premiers bilans.</p>
    <p>Lire dans l'application Ajoutez-nous à vos favoris</p>
    <p>Le séisme de magnitude 7,2 s'est produit à une profondeur de cinquante kilomètres, selon l'agence météorologique.</p>
    <p>Les autorités ont levé l'alerte au tsunami en fin de matinée, après plusieurs heures de surveillance des côtes.</p>
    </article></body></html>"""
    r = extract(junk, "https://example.org/b", "Séisme au large du Japon")
    texts = " ".join(b.get("text", "") for b in r["blocks"])
    assert texts.startswith("Un puissant tremblement")
    for bad in ("Civilité", "Mot de passe", "cookies", "Ajoutez-nous"):
        assert bad not in texts


def test_google_news_links_are_not_read():
    import asyncio
    from counterpoint import reader
    try:
        asyncio.run(reader.read("https://news.google.com/rss/articles/abc"))
        assert False
    except reader.Unsupported:
        pass
