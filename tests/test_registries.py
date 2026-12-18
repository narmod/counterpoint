import os
import tempfile
import time
from pathlib import Path

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from counterpoint.registries import StateMedia, Wikidata, _kind  # noqa: E402
from counterpoint.scoring import score_source  # noqa: E402

ROWS = [
    {"id": "SMM-0010", "iso3": "FRA", "entity": "France Télévisions", "class": "ISFM", "status_2026": "Active",
     "assets": "National television: France 2, France 3 and franceinfo", "url": "https://x/ftv", "year": "2026"},
    {"id": "SMM-0099", "iso3": "QAT", "entity": "Al Jazeera Media Network (AJMN)", "class": "SC", "status_2026": "Active",
     "assets": "Television: Al Jazeera Arabic, Al Jazeera English", "url": "https://x/aj", "year": "2026"},
    {"id": "SMM-0100", "iso3": "GBR", "entity": "British Broadcasting Corporation (BBC)", "class": "IP",
     "status_2026": "Active", "assets": "Television: BBC One", "url": "https://x/bbc", "year": "2026"},
]


def _smm():
    sm = StateMedia(Path(tempfile.mkdtemp()))
    sm.rows = ROWS
    return sm


def test_state_media_matching():
    sm = _smm()
    assert sm.match({"name": "franceinfo", "country": "FR"})["id"] == "SMM-0010"
    assert sm.match({"name": "Al Jazeera", "country": "QA", "site": "https://www.aljazeera.com"})["class"] == "SC"
    assert sm.match({"name": "BBC News", "country": "GB", "site": "https://www.bbc.com/news"})["class"] == "IP"
    assert sm.match({"name": "Le Monde", "country": "FR", "site": "https://www.lemonde.fr"}) is None
    assert sm.match({"name": "x", "country": "FR", "state_media": "SMM-0100"})["id"] == "SMM-0100"


def test_score_uses_state_media():
    src = {"funding": {"model": "public_service"}}
    base = score_source(src, None)["score"]
    up = score_source({**src, "state_media": {"class": "IP", "url": "u"}}, None)
    down = score_source({**src, "state_media": {"class": "SC", "url": "u"}}, None)
    assert up["score"] > base > down["score"]
    assert any(r["key"] == "smm_IP" for r in up["reasons"])


def test_wikidata_absorb_and_owners():
    wd = Wikidata(Path(tempfile.mkdtemp()))
    b = lambda **kw: {k: {"value": v} for k, v in kw.items()}  # noqa: E731
    rows = [
        b(site="https://www.example.com/", item="http://www.wikidata.org/entity/Q1", itemLabel="Example Daily",
          owner="http://www.wikidata.org/entity/Q2", ownerLabel="Example Group",
          ownerType="http://www.wikidata.org/entity/Q4830453",
          up="http://www.wikidata.org/entity/Q3", upLabel="Jane Rich", upType="http://www.wikidata.org/entity/Q5",
          upNet="2500000000"),
        b(site="https://example.com", item="http://www.wikidata.org/entity/Q9", itemLabel="Some podcast"),
    ]
    src = {"id": "ex", "name": "Example Daily", "site": "https://www.example.com"}
    wd._absorb([src], rows)
    o = wd.owners(src)
    assert o["from"] == "wikidata" and o["ultimate"][0] == {"name": "Jane Rich", "kind": "billionaire", "share": 1.0}
    assert [c["owner"] for c in o["chain"]] == ["Example Group", "Jane Rich"]
    assert wd.due([src]) == []


def test_kind_words():
    assert _kind(set(), None, "Fédération Wallonie-Bruxelles") == "state"
    assert _kind(set(), None, "Scott Trust Limited") == "non_profit"
    assert _kind({"Q5"}, 3e6, "Someone") == "person"


def test_quiet_feeds_wait_their_turn():
    from counterpoint import app as appmod
    e = appmod.engine
    url = "https://quiet.example/feed"
    e.db.execute("INSERT OR REPLACE INTO feed_state(url, quiet, next_at) VALUES(?, ?, ?)", (url, 9, time.time() + 3600))
    st = {r["url"]: r for r in e.db.query("SELECT * FROM feed_state")}
    assert st[url]["next_at"] > time.time()


def test_same_investigation_is_reused():
    from counterpoint import app as appmod
    inv = appmod.investigations
    p = {"all": "zorbania sommet", "date_from": "2026-12-01", "date_to": "2026-12-10", "local": True,
         "google": False, "gdelt": False, "wikipedia": False, "searx": False, "outlets": False, "social": False}
    from counterpoint.investigate import clean_params
    cp = clean_params(p, "FR")
    import json
    rid = appmod.engine.db.execute("INSERT INTO investigations(created, name, params, result, status) VALUES(?,?,?,?,?)",
                                   (time.time(), "x", json.dumps(cp), json.dumps({"found": 0}), "done")).lastrowid
    assert inv.same_recent(cp) == rid
    assert inv.same_recent({**cp, "all": "autre chose"}) is None
