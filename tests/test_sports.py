import asyncio
import os
import tempfile

os.environ.setdefault("COUNTERPOINT_DATA", tempfile.mkdtemp())
os.environ["COUNTERPOINT_NO_SCHEDULER"] = "1"

import pytest  # noqa: E402

from counterpoint import app as appmod  # noqa: E402
from counterpoint import sports  # noqa: E402

EV = {"id": "1", "date": "2026-12-20T20:00Z", "name": "Lyon at Marseille",
      "competitions": [{"status": {"type": {"state": "post", "shortDetail": "FT", "completed": True}},
                        "venue": {"fullName": "Vélodrome"},
                        "competitors": [
                            {"homeAway": "away", "score": "1", "team": {"id": "167", "displayName": "Lyon"}},
                            {"homeAway": "home", "score": {"displayValue": "2"}, "winner": True,
                             "team": {"id": "176", "displayName": "Marseille"}}]}]}


def test_event_normalised_home_first():
    e = sports.event(EV, "soccer", "fra.1")
    assert e["state"] == "post" and e["detail"] == "FT"
    assert [c["name"] for c in e["competitors"]] == ["Marseille", "Lyon"]
    assert e["competitors"][0]["score"] == "2"


def test_standings_and_team(monkeypatch):
    async def fake_get(url, params=None, ttl=0):
        if url.endswith("/standings"):
            return {"name": "Ligue 1", "children": [{"name": "Ligue 1", "standings": {"entries": [
                {"team": {"id": "2", "displayName": "B"}, "stats": [{"name": "rank", "value": 2}, {"name": "points", "displayValue": "30"}]},
                {"team": {"id": "1", "displayName": "A"}, "stats": [{"name": "rank", "value": 1}, {"name": "points", "displayValue": "33"}]},
            ]}}]}
        if url.endswith("/schedule"):
            pre = {**EV, "id": "2", "date": "2026-12-27T20:00Z",
                   "competitions": [{**EV["competitions"][0], "status": {"type": {"state": "pre"}}}]}
            return {"team": {"displayName": "Lyon", "standingSummary": "5th in Ligue 1"},
                    "events": [EV] if not params else [pre]}
        raise AssertionError(url)
    monkeypatch.setattr(sports, "_get", fake_get)
    st = asyncio.run(sports.standings("soccer", "fra.1"))
    assert [r["name"] for r in st["groups"][0]["rows"]] == ["A", "B"]
    tm = asyncio.run(sports.team("soccer", "fra.1", "167"))
    assert tm["name"] == "Lyon" and len(tm["past"]) == 1 and len(tm["upcoming"]) == 1
    with pytest.raises(ValueError):
        asyncio.run(sports.team("soccer", "../x", "1"))


def test_clean_sports_rejects_bad_values():
    out = appmod._clean_sports({"leagues": ["soccer/fra.1", "nope/x", "soccer/../a"],
                                "teams": [{"sport": "soccer", "league": "fra.1", "id": "167", "name": "Lyon"},
                                          {"sport": "soccer", "league": "fra.1", "id": "abc"}]})
    assert out["leagues"] == ["soccer/fra.1"]
    assert [t["id"] for t in out["teams"]] == ["167"]


def test_week_uses_league_calendar_over_a_break(monkeypatch):
    from datetime import datetime, timedelta, timezone
    today = datetime.now(timezone.utc).date()
    last, nxt = (today - timedelta(days=5)).isoformat(), (today + timedelta(days=16)).isoformat()
    asked = []

    async def fake_get(url, params=None, ttl=0):
        day = (params or {}).get("dates")
        asked.append(day)
        evs = []
        if day == last.replace("-", ""):
            evs = [{**EV, "id": "10", "date": last + "T20:00Z"}]
        if day == nxt.replace("-", ""):
            evs = [{**EV, "id": "11", "date": nxt + "T20:00Z"}]
        return {"leagues": [{"name": "Ligue 1", "calendar": [last + "T07:00Z", nxt + "T07:00Z"]}], "events": evs}
    monkeypatch.setattr(sports, "_get", fake_get)
    wk = asyncio.run(sports.week("soccer", "fra.1"))
    assert [e["id"] for e in wk["events"]] == ["10", "11"]
    assert len(asked) == 4   # calendar + last day + today + next day
