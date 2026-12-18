"""Sports results: scores, fixtures and tables of any league ESPN covers, and the reader's teams.

Source: ESPN's public JSON endpoints (site.api.espn.com), the ones its own website and apps use.
No key, free, hundreds of competitions (football from every continent, rugby, basketball, tennis,
Formula 1, ice hockey, American sports…). They are not an official, documented API: ESPN can change
them, so every call is cached and failures are shown, never fatal.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

import httpx

log = logging.getLogger(__name__)
SITE = "https://site.api.espn.com/apis/site/v2/sports"
STANDINGS = "https://site.api.espn.com/apis/v2/sports"
DROPDOWN = "https://site.web.api.espn.com/apis/site/v2/leagues/dropdown"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

SPORTS = ["soccer", "rugby", "basketball", "tennis", "racing", "hockey", "football", "baseball", "mma", "golf"]

# A starting list; the full list of each sport is read from ESPN (see leagues()).
# (sport, league slug, name, country code or "" for international)
KNOWN = [
    ("soccer", "fra.1", "Ligue 1", "FR"), ("soccer", "fra.2", "Ligue 2", "FR"),
    ("soccer", "fra.coupe_de_france", "Coupe de France", "FR"), ("soccer", "fra.w.1", "Première Ligue (F)", "FR"),
    ("soccer", "uefa.champions", "UEFA Champions League", ""), ("soccer", "uefa.europa", "UEFA Europa League", ""),
    ("soccer", "uefa.europa.conf", "UEFA Conference League", ""), ("soccer", "uefa.nations", "UEFA Nations League", ""),
    ("soccer", "uefa.euro", "UEFA Euro", ""), ("soccer", "fifa.world", "FIFA World Cup", ""),
    ("soccer", "fifa.worldq.uefa", "World Cup qualifiers (Europe)", ""), ("soccer", "fifa.cwc", "FIFA Club World Cup", ""),
    ("soccer", "eng.1", "Premier League", "GB"), ("soccer", "eng.2", "Championship", "GB"), ("soccer", "eng.fa", "FA Cup", "GB"),
    ("soccer", "esp.1", "LaLiga", "ES"), ("soccer", "ger.1", "Bundesliga", "DE"), ("soccer", "ita.1", "Serie A", "IT"),
    ("soccer", "por.1", "Liga Portugal", "PT"), ("soccer", "ned.1", "Eredivisie", "NL"), ("soccer", "bel.1", "Pro League", "BE"),
    ("soccer", "sco.1", "Scottish Premiership", "GB"), ("soccer", "tur.1", "Süper Lig", "TR"), ("soccer", "sui.1", "Super League", "CH"),
    ("soccer", "usa.1", "MLS", "US"), ("soccer", "mex.1", "Liga MX", "MX"), ("soccer", "bra.1", "Brasileirão", "BR"),
    ("soccer", "arg.1", "Liga Profesional", "AR"), ("soccer", "ksa.1", "Saudi Pro League", "SA"), ("soccer", "jpn.1", "J1 League", "JP"),
    ("soccer", "conmebol.libertadores", "Copa Libertadores", ""), ("soccer", "caf.nations", "Africa Cup of Nations", ""),
    ("rugby", "270559", "Top 14", "FR"), ("rugby", "180659", "Six Nations", ""), ("rugby", "271937", "Champions Cup", ""),
    ("rugby", "267979", "Premiership Rugby", "GB"), ("rugby", "164205", "Rugby World Cup", ""),
    ("basketball", "nba", "NBA", "US"), ("basketball", "wnba", "WNBA", "US"),
    ("tennis", "atp", "ATP", ""), ("tennis", "wta", "WTA", ""),
    ("racing", "f1", "Formula 1", ""), ("hockey", "nhl", "NHL", "US"), ("football", "nfl", "NFL", "US"),
    ("baseball", "mlb", "MLB", "US"), ("mma", "ufc", "UFC", ""), ("golf", "pga", "PGA Tour", "US"),
]

_cache: dict[str, tuple[float, object]] = {}


async def _get(url: str, params: dict | None = None, ttl: int = 120) -> dict:
    key = url + "?" + "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=8.0), follow_redirects=True,
                                 headers={"User-Agent": UA, "Accept": "application/json"}) as client:
        r = await client.get(url, params=params)
    if r.status_code >= 400:
        raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
    data = r.json()
    if len(_cache) > 500:
        _cache.clear()
    _cache[key] = (time.time(), data)
    return data


def _check(sport: str, league: str) -> None:
    if sport not in SPORTS or not league or len(league) > 60 or "/" in league or ".." in league:
        raise ValueError("unknown sport or league")


# -- leagues ---------------------------------------------------------------------------------------
async def leagues(sport: str) -> list[dict]:
    """Every competition ESPN has for a sport (cached a week), with the known ones first."""
    if sport not in SPORTS:
        raise ValueError("unknown sport")
    out = {k[1]: {"sport": k[0], "league": k[1], "name": k[2], "country": k[3]} for k in KNOWN if k[0] == sport}
    try:
        data = await _get(DROPDOWN, {"sport": sport, "limit": 500, "lang": "en", "region": "us",
                                     "calendartype": "whitelist"}, ttl=7 * 86400)
        for lg in data.get("leagues") or []:
            slug = lg.get("slug") or lg.get("abbreviation")
            if slug and slug not in out:
                out[slug] = {"sport": sport, "league": slug, "name": lg.get("name") or slug, "country": ""}
    except Exception as exc:   # the list is a convenience: the known leagues still work
        log.info("league list for %s unavailable: %s", sport, exc)
    return list(out.values())


# -- matches -------------------------------------------------------------------------------------
def _competitor(c: dict) -> dict:
    team = c.get("team") or c.get("athlete") or {}
    score = c.get("score")
    if isinstance(score, dict):
        score = score.get("displayValue") or score.get("value")
    return {"id": team.get("id"), "name": team.get("displayName") or team.get("shortDisplayName") or team.get("fullName"),
            "short": team.get("shortDisplayName") or team.get("abbreviation"),
            "logo": team.get("logo") or ((team.get("logos") or [{}])[0].get("href")) or (team.get("flag") or {}).get("href"),
            "score": score, "winner": c.get("winner"), "home": c.get("homeAway") == "home"}


def event(e: dict, sport: str = "", league: str = "") -> dict:
    comp = (e.get("competitions") or [{}])[0]
    status = (comp.get("status") or e.get("status") or {}).get("type") or {}
    competitors = [_competitor(c) for c in comp.get("competitors") or []]
    competitors.sort(key=lambda c: not c["home"])   # home team first, as in Europe
    return {"id": e.get("id"), "sport": sport, "league": league, "date": e.get("date"),
            "name": e.get("name") or e.get("shortName"),
            "state": status.get("state"),          # pre | in | post
            "detail": status.get("shortDetail") or status.get("detail"),
            "completed": status.get("completed"),
            "venue": ((comp.get("venue") or {}).get("fullName")),
            "competitors": competitors}


async def scoreboard(sport: str, league: str, day: str | None = None) -> dict:
    _check(sport, league)
    params = {"dates": day.replace("-", "")} if day else {}
    data = await _get(f"{SITE}/{sport}/{league}/scoreboard", params, ttl=60)
    lg = (data.get("leagues") or [{}])[0]
    events = [event(e, sport, league) for e in data.get("events") or []]
    return {"sport": sport, "league": league, "name": lg.get("name") or lg.get("abbreviation") or league,
            "logo": ((lg.get("logos") or [{}])[0].get("href")), "day": (data.get("day") or {}).get("date"),
            "events": events}


def _calendar_days(data: dict) -> list:
    """Match days a league publishes in its scoreboard calendar (football: one entry per match day)."""
    days = set()
    for lg in data.get("leagues") or []:
        for c in lg.get("calendar") or []:
            if isinstance(c, str):
                days.add(c[:10])
    return sorted(days)


async def week(sport: str, league: str) -> dict:
    """Recent results and upcoming matches.

    Uses the league's own calendar when it has one (last match days and next ones, so a winter break
    still shows the last round and the next), else the days from 3 days ago to 4 days ahead, else a
    date range (tournaments: tennis, F1, golf)."""
    _check(sport, league)
    today = datetime.now(timezone.utc).date()
    base = await _get(f"{SITE}/{sport}/{league}/scoreboard", ttl=600)
    cal = _calendar_days(base)
    if cal:
        iso = today.isoformat()
        days = [d for d in cal if d < iso][-3:] + [iso] + [d for d in cal if d > iso][:3]
    else:
        days = [(today + timedelta(days=d)).isoformat() for d in range(-3, 5)]
    res = await asyncio.gather(*(scoreboard(sport, league, d) for d in days), return_exceptions=True)
    ok = [r for r in res if isinstance(r, dict)]
    head = ok[0] if ok else await scoreboard(sport, league)
    seen, events = set(), []

    def add(evs):
        for ev in evs:
            if ev["id"] not in seen:
                seen.add(ev["id"])
                events.append(ev)

    for r in ok:
        add(r["events"])
    if not events:
        add(head["events"])
    if not events and not cal:
        try:   # tournaments: one call over a long range (football refuses ranges)
            rng = f"{(today - timedelta(days=21)):%Y%m%d}-{(today + timedelta(days=120)):%Y%m%d}"
            data = await _get(f"{SITE}/{sport}/{league}/scoreboard", {"dates": rng, "limit": 300}, ttl=600)
            evs = sorted((event(e, sport, league) for e in data.get("events") or []), key=lambda e: e["date"] or "")
            add([e for e in evs if e["state"] != "pre"][-3:] + [e for e in evs if e["state"] == "pre"][:5])
        except Exception as exc:
            log.info("range scoreboard for %s/%s unavailable: %s", sport, league, exc)
    events.sort(key=lambda e: e["date"] or "")
    return {**head, "events": events}


def _stat(entry: dict, *names: str):
    for s in entry.get("stats") or []:
        if s.get("name") in names or s.get("abbreviation") in names or s.get("type") in names:
            return s.get("displayValue") if s.get("displayValue") is not None else s.get("value")
    return None


async def standings(sport: str, league: str) -> dict:
    _check(sport, league)
    data = await _get(f"{STANDINGS}/{sport}/{league}/standings", ttl=1800)
    groups = []
    nodes = data.get("children") or [data]
    for node in nodes:
        entries = (node.get("standings") or {}).get("entries") or []
        rows = []
        for e in entries:
            team = e.get("team") or {}
            rows.append({"id": team.get("id"), "name": team.get("displayName") or team.get("name"),
                         "short": team.get("abbreviation"), "logo": ((team.get("logos") or [{}])[0].get("href")),
                         "rank": _stat(e, "rank", "playoffSeed"), "played": _stat(e, "gamesPlayed", "GP"),
                         "wins": _stat(e, "wins", "W"), "draws": _stat(e, "ties", "D", "draws"),
                         "losses": _stat(e, "losses", "L"), "diff": _stat(e, "pointDifferential", "GD", "differential"),
                         "points": _stat(e, "points", "P", "PTS"),
                         "note": (e.get("note") or {}).get("description")})
        rows.sort(key=lambda r: float(r["rank"]) if str(r["rank"] or "").replace(".", "").isdigit() else 999)
        if rows:
            groups.append({"name": node.get("name") or data.get("name"), "rows": rows})
    season = next(((n.get("standings") or {}).get("season") for n in nodes if (n.get("standings") or {}).get("season")), None)
    label = next(((n.get("standings") or {}).get("seasonDisplayName") for n in nodes
                  if (n.get("standings") or {}).get("seasonDisplayName")), None)
    # some competitions (rugby) only have an old season at the source: say so instead of showing it as current
    stale = bool(season) and int(season) < datetime.now(timezone.utc).year - 1
    return {"sport": sport, "league": league, "name": data.get("name"), "season": label or season,
            "stale": stale, "groups": groups}


async def teams(sport: str, league: str) -> list[dict]:
    _check(sport, league)
    data = await _get(f"{SITE}/{sport}/{league}/teams", ttl=86400)
    out = []
    for sp in data.get("sports") or []:
        for lg in sp.get("leagues") or []:
            for t in lg.get("teams") or []:
                team = t.get("team") or {}
                out.append({"id": team.get("id"), "name": team.get("displayName"), "short": team.get("abbreviation"),
                            "logo": ((team.get("logos") or [{}])[0].get("href"))})
    out.sort(key=lambda t: t["name"] or "")
    return out


async def team(sport: str, league: str, team_id: str) -> dict:
    """A team's last results and next matches (league and cups ESPN links to it)."""
    _check(sport, league)
    if not str(team_id).isdigit():
        raise ValueError("bad team id")
    base = f"{SITE}/{sport}/{league}/teams/{team_id}/schedule"
    calls = [_get(base, ttl=600)]
    if sport == "soccer":
        calls.append(_get(base, {"fixture": "true"}, ttl=600))   # football: upcoming matches are a separate list
    res = await asyncio.gather(*calls, return_exceptions=True)
    events, seen, info = [], set(), {}
    for r in res:
        if not isinstance(r, dict):
            continue
        info = info or (r.get("team") or {})
        for e in r.get("events") or []:
            if e.get("id") not in seen:
                seen.add(e.get("id"))
                events.append(event(e, sport, league))
    if not events and isinstance(res[0], Exception):
        raise res[0]
    events.sort(key=lambda e: e["date"] or "")
    past = [e for e in events if e["state"] == "post"][-5:]
    live = [e for e in events if e["state"] == "in"]
    upcoming = [e for e in events if e["state"] == "pre"][:5]
    return {"id": str(team_id), "sport": sport, "league": league, "name": info.get("displayName"),
            "logo": ((info.get("logo") or "") if isinstance(info.get("logo"), str) else "") or
                    ((info.get("logos") or [{}])[0].get("href")),
            "standing": info.get("standingSummary") or info.get("recordSummary"),
            "past": past, "live": live, "upcoming": upcoming}
