import os
import tempfile
import time

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from counterpoint import app as appmod  # noqa: E402

engine = appmod.engine


def _topic(tid, title, sources):
    now = time.time()
    db = engine.db
    camps = [engine.source_map()[s]["camp"] for s in sources]
    db.execute("INSERT OR REPLACE INTO topics (id, title, first_ts, last_ts, article_count, source_count, "
               "mainstream_count, independent_count, themes, terms, digest) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (tid, title, now, now, len(sources), len(set(sources)), camps.count("mainstream"),
                camps.count("independent"), "[]", "[]", None))
    for i, s in enumerate(sources):
        db.execute("INSERT INTO articles (guid, source_id, title, url, summary, published, fetched, topic_id) "
                   "VALUES (?,?,?,?,?,?,?,?)", (f"bs-{tid}-{i}", s, title, f"https://x/{tid}/{i}", "", now, now, tid))


def test_blindspots_split_by_camp():
    smap = engine.source_map()
    main = [s for s, v in smap.items() if v.get("camp") == "mainstream"][:3]
    indie = [s for s, v in smap.items() if v.get("camp") == "independent"][:3]
    _topic(9001, "Quornix only mainstream", main[:2] + [main[0]])
    _topic(9002, "Quornix only independent", indie[:3])
    _topic(9003, "Quornix both sides", [main[0], indie[0]])
    _topic(9004, "Quornix single voice", [indie[0], indie[0]])
    d = appmod.blindspots(zone=None, theme=None, min_outlets=2)
    m = {x["id"]: x for x in d["mainstream"]}
    i = {x["id"]: x for x in d["independent"]}
    assert 9001 in m and m[9001]["outlets"] == 2          # one outlet posting twice counts once
    assert 9002 in i and i[9002]["outlets"] == 3
    assert 9003 not in m and 9003 not in i
    assert 9004 not in i                                    # a single outlet is not a blind spot
    assert d["enabled"]["independent"] >= 1
