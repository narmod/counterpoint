import os
import tempfile
import time
from datetime import date

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

from counterpoint import app as appmod  # noqa: E402
from counterpoint.explore import dates_in, kind_of, names_in  # noqa: E402

engine = appmod.engine


def test_names_in():
    found = names_in("Emmanuel Macron reçoit Ursula von der Leyen. Lundi Gabriel Attal parle.")
    assert "Emmanuel Macron" in found and "Ursula von der Leyen" in found and "Gabriel Attal" in found
    assert not names_in("Le Président parle")


def test_dates_in_future_only():
    pub = time.mktime(date(2026, 12, 10).timetuple())
    got = dates_in("Le vote aura lieu le 15 janvier. Il est né le 3 mars 1990. Hier, 2 décembre, rien.", pub)
    assert [d for d, _ in got] == [date(2027, 1, 15)]
    assert kind_of(got[0][1]) == "vote"
    en = dates_in("The trial opens on January 20, 2027.", pub)
    assert en and en[0][0] == date(2027, 1, 20) and kind_of(en[0][1]) == "justice"


def _sources(n=2):
    sm = engine.source_map()
    return sm, [s for s, v in sm.items() if v.get("enabled")][:n]


def test_agenda_and_trends_and_names():
    sm, sids = _sources(3)
    now = time.time()
    items = [{"guid": f"ex-{i}", "url": f"https://x/ex{i}", "image": None, "author": None,
              "title": f"Zorbania : Karel Brummond annonce un sommet ({i})",
              "summary": "Karel Brummond réunira les dirigeants le 12 mars prochain.", "published": now - 600 * i}
             for i in range(6)]
    for i, sid in enumerate(sids):
        engine._store(items[i * 2:(i + 1) * 2], sm[sid], {"url": "x"}, {})
    names = [r["name"] for r in engine.explore.names()]
    assert "Karel Brummond" in names
    ag = engine.explore.agenda(days=365)
    assert any("Brummond" in e["sentence"] and e["kind"] == "meeting" for e in ag)
    tr = engine.explore.trends()
    assert set(tr) >= {"rising", "falling", "busiest", "hours"}


def test_reads_and_diet():
    engine.explore.clear_reads()
    aid = engine.db.query("SELECT id FROM articles LIMIT 1")[0]["id"]
    assert engine.explore.record_read(aid) and engine.explore.record_read(aid)
    assert not engine.explore.record_read(10 ** 9)
    d = engine.explore.diet()
    assert d["reads"] == 1 and d["distinct_outlets"] == 1 and d["bubble"] is None
    engine.explore.clear_reads()
    assert engine.explore.diet()["reads"] == 0
