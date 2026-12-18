import os
import tempfile
import time

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from counterpoint import app as appmod  # noqa: E402
from counterpoint.archive import fts_query  # noqa: E402

engine = appmod.engine


def test_fts_query_is_safe():
    assert fts_query('élection "Conseil d\'État" -sondage') == '"élection" AND "Conseil d État" NOT "sondage"'
    assert fts_query("Marseill") == '"Marseill"*'
    assert fts_query('") OR 1=1 --') in ('"OR" AND "1" AND "1"*', '"OR" AND "1" AND "1"')
    assert fts_query("   ") == ""


def test_archive_keeps_headlines_after_purge_and_searches():
    sm = engine.source_map()
    sid = next(s for s, v in sm.items() if v.get("enabled"))
    old = time.time() - 40 * 86400
    engine._store([{"guid": "arc-1", "url": "https://x/arc1", "title": "Le Grumvald adopte une réforme des écluses",
                    "summary": "Les élus du Grumvald ont voté.", "image": None, "author": None, "published": old}],
                  sm[sid], {"url": "x"}, {})
    engine._purge()
    assert not engine.db.query("SELECT id FROM articles WHERE guid='arc-1'")
    r = appmod.archive_search(q="grumvald ecluse", since=None, until=None, camp=None, source=None, theme=None)
    assert r["total"] == 1 and r["results"][0]["source_name"] == sm[sid]["name"]
    assert r["weeks"] and r["archive"]["articles"] >= 1
    assert appmod.archive_search(q="grumvald -réforme", since=None, until=None, camp=None, source=None,
                                 theme=None)["total"] == 0


def test_archive_follows_headline_change():
    sm = engine.source_map()
    sid = next(s for s, v in sm.items() if v.get("enabled"))
    item = {"guid": "arc-2", "url": "https://x/arc2", "title": "Premier titre Plovdark", "summary": "x",
            "image": None, "author": None, "published": time.time()}
    engine._store([item], sm[sid], {"url": "x"}, {})
    engine._store([{**item, "title": "Second titre Zibrelle"}], sm[sid], {"url": "x"}, {})
    hit = lambda q: appmod.archive_search(q=q, since=None, until=None, camp=None, source=None, theme=None)["total"]
    assert hit("Zibrelle") == 1 and hit("Plovdark") == 0


def test_summary_shape():
    d = appmod.news_summary(period="day", zone=None, theme=None)
    assert {"main", "sections", "local", "counts"} <= set(d)
