import os
import tempfile
import time

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from counterpoint import app as appmod  # noqa: E402
from counterpoint.insight import changed, copy_groups, wire_of  # noqa: E402

engine = appmod.engine

WIRE = ("Le Parlement de Zentravie a adopté mardi soir une loi controversée sur la surveillance des réseaux "
        "sociaux, malgré des manifestations dans la capitale, selon des sources parlementaires citées par l'agence.")


def test_wire_credit():
    assert wire_of({"summary": "Texte (AFP)"}) == "AFP"
    assert wire_of({"author": "Le Monde avec AFP"}) == "AFP"
    assert wire_of({"title": "L'AP-HP recrute"}) is None
    assert wire_of({"summary": "Une enquête de l'AFP révèle"}) is None


def test_copy_groups_find_same_text_across_outlets():
    now = time.time()
    arts = [
        {"id": 1, "source_id": "a", "title": "Zentravie : loi adoptée", "summary": WIRE + " (AFP)", "published": now - 300, "url": "u1"},
        {"id": 2, "source_id": "b", "title": "Zentravie vote la loi", "summary": WIRE, "published": now - 100, "url": "u2"},
        {"id": 3, "source_id": "c", "title": "Autre sujet", "summary": "Rien à voir avec ce texte, un reportage écrit par la rédaction sur le marché de Noël de la ville et ses artisans locaux.", "published": now, "url": "u3"},
        {"id": 4, "source_id": "a", "title": "Doublon", "summary": WIRE, "published": now, "url": "u4"},
    ]
    groups = copy_groups(arts)
    assert len(groups) == 1
    g = groups[0]
    assert g["articles"][0]["id"] == 1 and g["wire"] == "AFP" and g["outlets"] == 2
    assert 3 not in [a["id"] for a in g["articles"]]


def test_changed_ignores_cosmetic_edits():
    assert not changed("Le titre  d’origine", "le titre d'origine")
    assert changed("Trois morts dans un incendie", "Quatre morts dans un incendie")


def test_headline_change_recorded_and_article_updated():
    src = next(iter(engine.source_map()))
    item = {"guid": "hc-1", "url": "https://x/hc", "title": "Premier titre de Quorvat", "summary": "Résumé.",
            "image": None, "author": None, "published": time.time()}
    feed = {"url": "https://x/feed"}
    s = engine.source_map()[src]
    engine._store([item], s, feed, {})
    engine._store([{**item, "title": "Nouveau titre de Quorvat, plus prudent"}], s, feed, {})
    rows = appmod.headline_changes(source=src, limit=10)
    mine = [r for r in rows if r["current_title"].endswith("plus prudent")]
    assert mine and [v["title"] for v in mine[0]["versions"]] == ["Premier titre de Quorvat",
                                                                   "Nouveau titre de Quorvat, plus prudent"]
    st = appmod.source_stats(src)
    assert st["articles"] >= 1 and st["title_changes"] >= 1
    assert any(r["id"] == src for r in appmod.outlets_table())


def test_source_themes_listed_once():
    src = next(iter(engine.source_map()))
    st = appmod.source_stats(src)
    names = [x["theme"] for x in st.get("themes", [])]
    assert len(names) == len(set(names))


def test_article_cards_carry_marks():
    sm = engine.source_map()
    ids = [s for s, v in sm.items() if v.get("enabled")][:2]
    now = time.time()
    for k, sid in enumerate(ids):
        engine._store([{"guid": f"mk-{k}", "url": f"https://x/mk{k}", "title": f"Zentravie mk {k}",
                        "summary": WIRE + (" (AFP)" if k == 0 else ""), "image": None, "author": None,
                        "published": now - 600 + k * 300}], sm[sid], {"url": "x"}, {})
    engine.insight.copies(refresh=True)
    rows = {a["guid"]: a for a in engine.articles(limit=1000) if a["guid"].startswith("mk-")}
    assert rows["mk-0"]["wire"] == "AFP" and rows["mk-0"]["copy"]["reprinted"] == 1
    assert rows["mk-1"]["copy"]["copy_of"] == sm[ids[0]]["name"]
