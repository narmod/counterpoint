"""Investigation mode: search one subject as widely as possible, then put the results in order.

Where it searches (all free, no account):
- the articles Counterpoint already collected from its own sources;
- Google News, French edition and the editions of foreign countries, with the keywords translated
  into each country's language (Google returns up to 100 articles per query, so long periods are
  cut into several windows);
- GDELT (gdeltproject.org), an open index of the world's online news in 65 languages (last 3 months);
- Wikipedia, for background on the subject;
- SearXNG, an open-source metasearch engine run on the same machine (Bing, DuckDuckGo, Qwant, Mojeek,
  Brave…), so the search does not depend on Google alone (see searx.py);
- open networks, kept apart as unverified: Mastodon (hashtags), Bluesky, Lemmy, Reddit, Hacker News and
  PeerTube videos (SepiaSearch), all through their public interfaces, without an account;
- the search page of each enabled outlet, when it offers results as a feed (WordPress sites, most
  independent outlets), which finds articles that search engines rank low.

Then, without AI: duplicates removed, foreign headlines translated, articles grouped into events
(same clustering as the front page), a timeline, the outlets and countries that covered it, the names
most often quoted next to it.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus, urlparse

import httpx

from . import cluster as clustering
from . import searx
from .abroad import COUNTRIES, _INDEX as COUNTRY_WORDS, google_edition
from .fetcher import USER_AGENT, fetch_feed, make_client, normalise_url
from .text import fold, proper_nouns, stem, tokens

log = logging.getLogger(__name__)

GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_DAYS = 90            # GDELT DOC searches the last 3 months
GDELT_PAUSE = 6.5          # GDELT allows one request every 5 seconds: keep a margin
GDELT_CHUNK_DAYS = 15      # a long period is asked in pieces (each returns at most 250 articles)
GDELT_MAX_CHUNKS = 6
GDELT_CACHE_S = 6 * 3600   # the same request within 6 hours is answered from memory


class _Gdelt:
    """One queue for the whole app: GDELT sees at most one request every GDELT_PAUSE seconds, whoever asks.
    Answers are kept GDELT_CACHE_S, so running the same investigation again costs GDELT nothing."""

    def __init__(self):
        self.lock: asyncio.Lock | None = None
        self.next_at = 0.0
        self.cache: dict[tuple, tuple[float, dict]] = {}

    async def get(self, client: httpx.AsyncClient, params: dict) -> tuple[dict | None, str | None]:
        key = tuple(sorted(params.items()))
        hit = self.cache.get(key)
        if hit and time.time() - hit[0] < GDELT_CACHE_S:
            return hit[1], None
        if self.lock is None:
            self.lock = asyncio.Lock()
        error = None
        for attempt in range(4):
            async with self.lock:
                wait = self.next_at - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                try:
                    r = await client.get(GDELT_URL, params=params)
                except httpx.HTTPError as exc:
                    error = type(exc).__name__
                    r = None
                # after a refusal, leave GDELT alone longer before the next request
                limited = r is not None and (r.status_code == 429 or "limit requests" in r.text)
                self.next_at = time.monotonic() + GDELT_PAUSE * (1 + 2 * attempt if limited else 1)
            if r is None:
                continue
            text = r.text.strip()
            if r.status_code == 200 and text.startswith("{"):
                try:
                    data = r.json()
                except ValueError:
                    return None, "invalid answer"
                self.cache[key] = (time.time(), data)
                if len(self.cache) > 300:
                    for k in sorted(self.cache, key=lambda k: self.cache[k][0])[:100]:
                        del self.cache[k]
                return data, None
            error = (text or f"HTTP {r.status_code}")[:160]
            if not limited:
                break   # a real error (bad query…): retrying will not help
        return None, error


gdelt = _Gdelt()
GOOGLE_WINDOWS = 4         # at most this many date windows per Google edition
DEFAULT_FOREIGN = ["US", "GB", "DE", "ES", "IT"]
MAX_EDITIONS = 8
MAX_TRANSLATED = 400       # headlines translated per investigation
MAX_RESULTS = 800          # kept per investigation, the rest is trimmed (oldest web / network results first)
MAX_SOCIAL = 150
REFINE_FROM = 250          # above this many results, propose narrower searches
GROUPS = ("mainstream", "independent", "foreign", "other", "social")

GDELT_LANGS = {
    "english": "en", "french": "fr", "german": "de", "spanish": "es", "italian": "it", "portuguese": "pt",
    "russian": "ru", "ukrainian": "uk", "arabic": "ar", "hebrew": "he", "persian": "fa", "turkish": "tr",
    "chinese": "zh", "japanese": "ja", "korean": "ko", "dutch": "nl", "polish": "pl", "greek": "el",
    "hungarian": "hu", "romanian": "ro", "czech": "cs", "swedish": "sv", "norwegian": "nb", "danish": "da",
    "finnish": "fi", "bulgarian": "bg", "croatian": "hr", "serbian": "sr", "slovak": "sk", "slovenian": "sl",
    "hindi": "hi", "indonesian": "id", "malay": "ms", "thai": "th", "vietnamese": "vi", "urdu": "ur",
    "bengali": "bn", "catalan": "ca", "lithuanian": "lt", "latvian": "lv", "estonian": "et", "albanian": "sq",
}
GDELT_COUNTRIES = {
    "france": "FR", "united states": "US", "united kingdom": "GB", "germany": "DE", "spain": "ES", "italy": "IT",
    "belgium": "BE", "switzerland": "CH", "canada": "CA", "ukraine": "UA", "russia": "RU", "israel": "IL",
    "occupied palestinian territory": "PS", "lebanon": "LB", "iran": "IR", "syria": "SY", "turkey": "TR",
    "china": "CN", "taiwan": "TW", "japan": "JP", "south korea": "KR", "india": "IN", "brazil": "BR",
    "argentina": "AR", "mexico": "MX", "venezuela": "VE", "algeria": "DZ", "morocco": "MA", "tunisia": "TN",
    "senegal": "SN", "ivory coast": "CI", "cote d'ivoire": "CI", "mali": "ML", "egypt": "EG",
    "saudi arabia": "SA", "poland": "PL", "netherlands": "NL", "portugal": "PT", "greece": "GR",
    "hungary": "HU", "australia": "AU", "south africa": "ZA", "ireland": "IE", "austria": "AT",
    "sweden": "SE", "norway": "NO", "denmark": "DK", "finland": "FI", "romania": "RO", "czech republic": "CZ",
    "qatar": "QA", "united arab emirates": "AE", "pakistan": "PK", "nigeria": "NG", "kenya": "KE",
    "philippines": "PH", "indonesia": "ID", "malaysia": "MY", "singapore": "SG", "new zealand": "NZ",
    "luxembourg": "LU", "monaco": "MC", "cameroon": "CM", "congo": "CG", "madagascar": "MG", "haiti": "HT",
    "colombia": "CO", "chile": "CL", "peru": "PE", "cuba": "CU", "serbia": "RS", "croatia": "HR",
    "bulgaria": "BG", "slovakia": "SK", "georgia": "GE", "armenia": "AM", "azerbaijan": "AZ", "iraq": "IQ",
    "jordan": "JO", "afghanistan": "AF", "vietnam": "VN", "thailand": "TH", "hong kong": "HK",
}


# -- query --------------------------------------------------------------------------------------
def _terms(text: str) -> list[str]:
    """Split keywords, keeping "quoted phrases" together."""
    out = []
    for quoted, word in re.findall(r'"([^"]+)"|(\S+)', text or ""):
        term = (quoted or word).strip(" ,;")
        if term:
            out.append(term)
    return out


def clean_params(p: dict, home_country: str = "FR") -> dict:
    today = datetime.now(timezone.utc).date()

    def day(v, default):
        try:
            return datetime.strptime(str(v), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return default

    d_to = min(day(p.get("date_to"), today), today)
    d_from = day(p.get("date_from"), d_to - timedelta(days=30))
    if d_from > d_to:
        d_from, d_to = d_to, d_from
    countries = [c for c in (p.get("countries") or []) if c in COUNTRIES and c != home_country]
    out = {
        "all": " ".join(_terms(p.get("all")))[:200],
        "exact": (p.get("exact") or "").strip().strip('"')[:120],
        "any": " ".join(_terms(p.get("any")))[:200],
        "none": " ".join(_terms(p.get("none")))[:200],
        "date_from": d_from.isoformat(), "date_to": d_to.isoformat(),
        "local": bool(p.get("local", True)),
        "google": bool(p.get("google", True)),
        "foreign": bool(p.get("foreign", True)),
        "countries": countries,
        "auto_countries": bool(p.get("auto_countries", True)),
        "gdelt": bool(p.get("gdelt", True)),
        "wikipedia": bool(p.get("wikipedia", True)),
        "searx": bool(p.get("searx", True)),
        "outlets": bool(p.get("outlets", True)),
        "social": bool(p.get("social", True)),
        "translate": bool(p.get("translate", True)),
        "lang": (p.get("lang") or "fr")[:5],
        "name": (p.get("name") or "").strip()[:120],
    }
    if not (out["all"] or out["exact"] or out["any"]):
        raise ValueError("keywords required")
    return out


def describe(p: dict) -> str:
    parts = [p["all"]]
    if p["exact"]:
        parts.append(f'"{p["exact"]}"')
    if p["any"]:
        parts.append("(" + " | ".join(_terms(p["any"])) + ")")
    return " ".join(x for x in parts if x)


def _quote(term: str) -> str:
    return f'"{term}"' if " " in term else term


def google_query(all_: str, exact: str, any_: str, none: str, d_from: str, d_to: str) -> str:
    q = [_quote(t) for t in _terms(all_)]
    if exact:
        q.append(f'"{exact}"')
    anys = _terms(any_)
    if anys:
        q.append("(" + " OR ".join(_quote(t) for t in anys) + ")")
    q += [f"-{t}" for t in _terms(none) if " " not in t]
    # Google's before: is exclusive
    end = (datetime.strptime(d_to, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    q += [f"after:{d_from}", f"before:{end}"]
    return " ".join(q)


def gdelt_query(p: dict) -> str | None:
    """GDELT rejects words shorter than 3 letters and wants OR groups in parentheses."""
    q = [_quote(t) for t in _terms(p["all"]) if len(t) >= 3]
    if p["exact"]:
        q.append(f'"{p["exact"]}"')
    anys = [t for t in _terms(p["any"]) if len(t) >= 3]
    if len(anys) == 1:
        q.append(_quote(anys[0]))
    elif anys:
        q.append("(" + " OR ".join(_quote(t) for t in anys) + ")")
    if not q:
        return None
    q += [f"-{t}" for t in _terms(p["none"]) if " " not in t and len(t) >= 3]
    return " ".join(q)


def windows(d_from: str, d_to: str, n: int = GOOGLE_WINDOWS) -> list[tuple[str, str]]:
    a = datetime.strptime(d_from, "%Y-%m-%d")
    b = datetime.strptime(d_to, "%Y-%m-%d")
    days = (b - a).days + 1
    n = max(1, min(n, days // 7 or 1))
    step = days / n
    out = []
    for i in range(n):
        s = a + timedelta(days=round(i * step))
        e = a + timedelta(days=round((i + 1) * step) - 1)
        out.append((s.strftime("%Y-%m-%d"), min(e, b).strftime("%Y-%m-%d")))
    return out


def detect_countries(p: dict, home_country: str) -> list[str]:
    found = []
    for term in _terms(p["all"]) + _terms(p["any"]) + _terms(p["exact"]):
        for w in term.split():
            code = COUNTRY_WORDS.get(fold(w.strip(".,;:")))
            if code and code != home_country and code not in found:
                found.append(code)
    return found


def matches(text: str, p: dict) -> bool:
    f = fold(text)
    if any(fold(t) not in f for t in _terms(p["all"])):
        return False
    if p["exact"] and fold(p["exact"]) not in f:
        return False
    anys = _terms(p["any"])
    if anys and not any(fold(t) in f for t in anys):
        return False
    return not any(fold(t) in f for t in _terms(p["none"]))


def _domain(url: str | None) -> str:
    host = urlparse(url or "").netloc.lower()
    return host[4:] if host.startswith("www.") else host


# -- the run ---------------------------------------------------------------------------------------
class Investigation:
    def __init__(self, engine, translator, params: dict):
        self.engine = engine
        self.translator = translator
        self.home_country = engine.country
        self.p = params
        self.steps: list[dict] = []
        self.items: list[dict] = []
        self.context: dict | None = None
        self.status = "running"
        self.started = time.time()
        self.notes: list[str] = []
        sources = engine.sources()
        self.by_domain = {}
        for s in sources:
            d = _domain(s.get("site"))
            if d:
                self.by_domain.setdefault(d, s)
        self.smap = {s["id"]: s for s in sources}

    def step(self, key: str, label: str) -> dict:
        st = {"key": key, "label": label, "status": "running", "count": 0}
        self.steps.append(st)
        return st

    def source_for(self, domain: str) -> dict | None:
        while domain:
            if domain in self.by_domain:
                return self.by_domain[domain]
            if "." not in domain:
                return None
            domain = domain.split(".", 1)[1]
            if domain.count(".") == 0:
                return self.by_domain.get(domain)
        return None

    def add(self, item: dict, engine_name: str) -> None:
        item["engines"] = [engine_name]
        self.items.append(item)

    # -- engines ------------------------------------------------------------------
    async def search_local(self) -> None:
        st = self.step("local", "local")
        a = datetime.strptime(self.p["date_from"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
        b = datetime.strptime(self.p["date_to"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() + 86400
        terms = _terms(self.p["all"]) + ([self.p["exact"]] if self.p["exact"] else [])
        sql, params = "SELECT * FROM articles WHERE published >= ? AND published < ?", [a, b]
        for term in terms[:6]:
            sql += " AND (title LIKE ? OR summary LIKE ?)"
            params += [f"%{term}%", f"%{term}%"]
        rows = await asyncio.to_thread(self.engine.db.query, sql + " ORDER BY published DESC LIMIT 2000", params)
        n = 0
        for r in rows:
            if not matches(r["title"] + " " + (r["summary"] or ""), self.p):
                continue
            src = self.smap.get(r["source_id"]) or {}
            self.add({"url": r["url"], "title": r["title"], "summary": r["summary"] or "", "image": r["image"],
                      "published": r["published"], "lang": r["lang"] or src.get("lang"),
                      "source_name": src.get("name") or "Google News", "source_id": src.get("id"),
                      "domain": _domain(src.get("site") or r["url"]), "country": src.get("country") or self.home_country,
                      "local_id": r["id"]}, "local")
            n += 1
        st.update(status="done", count=n)

    async def _translated_query(self, lang: str) -> dict:
        """Keywords in the language of a foreign edition. Names are kept as they are."""
        p = self.p
        if not self.p["translate"] or lang == self.p["lang"] or not self.translator.enabled:
            return p
        parts = {k: p[k] for k in ("all", "exact", "any", "none") if p[k]}
        out = dict(p)
        for k, text in parts.items():
            terms = _terms(text)
            todo = [t for t in terms if not t[:1].isupper()]
            if not todo:
                continue
            tr = await self.translator.translate(todo, lang, p["lang"])
            mapping = {t: (x or t) for t, x in zip(todo, tr)}
            if k == "exact":
                out[k] = mapping.get(text, text)
            else:
                out[k] = " ".join(_quote(mapping.get(t, t)) for t in terms)
        return out

    async def search_google(self, country: str, client: httpx.AsyncClient, sem: asyncio.Semaphore) -> None:
        hl, gl, ceid = google_edition(country)
        lang = hl.split("-")[0]
        st = self.step(f"google-{country}", f"google:{country}")
        q = await self._translated_query(lang)
        st["query"] = describe(q)
        seen, n, errors = set(), 0, []
        for d_from, d_to in windows(self.p["date_from"], self.p["date_to"]):
            query = google_query(q["all"], q["exact"], q["any"], q["none"], d_from, d_to)
            url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl={hl}&gl={gl}&ceid={ceid}"
            async with sem:
                res = await fetch_feed(client, url)
            if res.get("error"):
                errors.append(res["error"])
                continue
            for it in res.get("items") or []:
                if it["guid"] in seen:
                    continue
                seen.add(it["guid"])
                outlet_url = it.get("source_url")
                domain = _domain(outlet_url)
                src = self.source_for(domain) if domain else None
                self.add({"url": it["url"], "title": it["title"], "summary": "", "image": None,
                          "published": it["published"], "lang": (src or {}).get("lang") or lang,
                          "source_name": (src or {}).get("name") or it.get("source_name") or domain or "Google News",
                          "source_id": (src or {}).get("id"), "domain": domain,
                          "country": (src or {}).get("country") or country, "via_google": True},
                         f"google:{country}")
                n += 1
        st.update(status="error" if errors and not n else "done", count=n, error=errors[0] if errors and not n else None)

    async def search_searx(self, client: httpx.AsyncClient) -> None:
        st = self.step("searx", "searx")
        base = (self.engine.settings.get("searx_url") or searx.DEFAULT_URL).rstrip("/")
        p = self.p
        query = " ".join(x for x in (p["all"], f'"{p["exact"]}"' if p["exact"] else "",
                                       " OR ".join(_terms(p["any"])),
                                       " ".join("-" + t for t in _terms(p["none"]))) if x).strip()
        st["query"] = query
        d_from = datetime.strptime(p["date_from"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        d_to = datetime.strptime(p["date_to"], "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(days=1)
        days = (datetime.now(timezone.utc) - d_from).days + 1
        n, errors, seen = 0, [], set()
        for category in ("news", "general"):
            for page in (1, 2):
                params = {"q": query, "format": "json", "categories": category, "pageno": page,
                          "language": p["lang"], "safesearch": 0}
                tr = searx.time_range(days)
                if tr:
                    params["time_range"] = tr
                try:
                    r = await client.get(base + "/search", params=params, timeout=25)
                    if r.status_code != 200:
                        errors.append(f"HTTP {r.status_code}")
                        break
                    results = r.json().get("results") or []
                except (httpx.HTTPError, ValueError) as exc:
                    errors.append("unreachable" if isinstance(exc, httpx.ConnectError) else type(exc).__name__)
                    break
                for it in results:
                    url = it.get("url") or ""
                    if not url.startswith("http") or url in seen:
                        continue
                    seen.add(url)
                    published = None
                    if it.get("publishedDate"):
                        try:
                            published = datetime.fromisoformat(str(it["publishedDate"]).replace("Z", "+00:00"))
                            if published.tzinfo is None:
                                published = published.replace(tzinfo=timezone.utc)
                        except ValueError:
                            published = None
                    if published and not (d_from <= published < d_to):
                        continue
                    if not published and category == "general":
                        continue   # plain web pages without a date: not news
                    domain = _domain(url)
                    src = self.source_for(domain)
                    engines = it.get("engines") or [it.get("engine")]
                    self.add({"url": url, "title": it.get("title") or "", "summary": it.get("content") or "",
                              "image": it.get("thumbnail") or it.get("img_src") or None,
                              "published": published.timestamp() if published else time.time(),
                              "date_unknown": not published, "lang": (src or {}).get("lang") or p["lang"],
                              "source_name": (src or {}).get("name") or domain, "source_id": (src or {}).get("id"),
                              "domain": domain, "country": (src or {}).get("country") or self.home_country,
                              "via": ", ".join(e for e in engines if e)[:80]}, "searx")
                    n += 1
                if len(results) < 10:
                    break
            if errors:
                break
        if errors and not n:
            st.update(status="error", error=errors[0])
        else:
            st.update(status="done", count=n)

    async def search_outlets(self, client: httpx.AsyncClient) -> None:
        """Each enabled outlet's own search, when it answers as a feed (WordPress: /?s=…&feed=rss2)."""
        st = self.step("outlets", "outlets")
        p = self.p
        words = " ".join(x for x in (p["exact"], p["all"]) if x).strip() or " ".join(_terms(p["any"])[:3])
        a = datetime.strptime(p["date_from"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
        b = datetime.strptime(p["date_to"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() + 86400
        outlets = [s for s in self.smap.values() if s.get("enabled") and s.get("site")]
        outlets.sort(key=lambda s: s.get("camp") != "independent")   # independents first
        sem = asyncio.Semaphore(6)
        counts = {"n": 0, "answered": 0}

        async def one(src: dict) -> None:
            url = src["site"].rstrip("/") + "/?s=" + quote_plus(words) + "&feed=rss2"
            async with sem:
                try:
                    res = await asyncio.wait_for(fetch_feed(client, url), 15)
                except Exception:  # a silent or slow outlet is not an error
                    return
            items = res.get("items") or []
            if res.get("error") or not items:
                return
            counts["answered"] += 1
            for it in items[:30]:
                if not (a <= (it.get("published") or 0) < b):
                    continue
                if not matches(it["title"] + " " + (it.get("summary") or ""), p):
                    continue
                self.add({"url": it["url"], "title": it["title"], "summary": it.get("summary") or "",
                          "image": it.get("image"), "published": it["published"],
                          "lang": src.get("lang"), "source_name": src.get("name"), "source_id": src.get("id"),
                          "domain": _domain(src.get("site")), "country": src.get("country") or self.home_country},
                         "outlets")
                counts["n"] += 1

        await asyncio.gather(*(one(s) for s in outlets[:80]))
        st.update(status="done", count=counts["n"], outlets=counts["answered"])

    # -- open networks (unverified, kept apart) ---------------------------------------------------
    MASTODON = ("mastodon.social", "piaille.fr", "mamot.fr")

    def _social_query(self) -> str:
        p = self.p
        return " ".join(x for x in (f'"{p["exact"]}"' if p["exact"] else "", p["all"]) if x).strip() \
            or " ".join(_terms(p["any"])[:3])

    async def _json(self, client: httpx.AsyncClient, url: str, params: dict | None = None):
        r = await client.get(url, params=params, timeout=20, headers={"Accept": "application/json"})
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        return r.json()

    def _add_social(self, network: str, url: str, text: str, author: str, published, extra: dict | None = None) -> bool:
        a = datetime.strptime(self.p["date_from"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
        b = datetime.strptime(self.p["date_to"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() + 86400
        if isinstance(published, str):
            try:
                published = datetime.fromisoformat(published.replace("Z", "+00:00")).timestamp()
            except ValueError:
                return False
        if not url or not text or not published or not (a <= published < b):
            return False
        seen = self.__dict__.setdefault("_social_seen", set())
        if url in seen:
            return False
        seen.add(url)
        if not matches_loose({"title": text, "summary": ""}, self.p):
            return False
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()
        self.add({"url": url, "title": text[:160] + ("…" if len(text) > 160 else ""), "summary": text[160:600],
                  "image": None, "published": published, "lang": None, "source_name": f"{network} · {author}"[:80],
                  "source_id": None, "domain": _domain(url), "country": None, "social": network, **(extra or {})},
                 f"social:{network}")
        return True

    async def search_social(self, client: httpx.AsyncClient) -> None:
        st = self.step("social", "social")
        q = self._social_query()
        st["query"] = q
        counts: dict[str, int] = {}
        errors: dict[str, str] = {}
        tags = {re.sub(r"[^\w]", "", t) for t in [self.p["exact"].replace(" ", "")] + _terms(self.p["all"]) if t}
        tags = [t for t in tags if len(t) >= 4][:3]

        async def mastodon():
            n, ok, last = 0, False, None
            for host in self.MASTODON:
                for tag in tags:
                    try:
                        posts = await self._json(client, f"https://{host}/api/v1/timelines/tag/{quote_plus(tag)}",
                                                 {"limit": 40})
                        ok = True
                    except Exception as exc:  # noqa: BLE001 - another instance may answer
                        last = exc
                        continue
                    for post in posts:
                        acc = post.get("account") or {}
                        n += self._add_social("Mastodon", post.get("url") or post.get("uri"), post.get("content") or "",
                                              acc.get("acct") or "", post.get("created_at"))
            if not ok and last:
                raise last
            return n

        async def bluesky():
            d = await self._json(client, "https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts",
                                 {"q": q, "limit": 50, "sort": "latest", "since": self.p["date_from"] + "T00:00:00Z"})
            n = 0
            for post in d.get("posts") or []:
                handle = (post.get("author") or {}).get("handle") or ""
                rkey = (post.get("uri") or "").rsplit("/", 1)[-1]
                rec = post.get("record") or {}
                n += self._add_social("Bluesky", f"https://bsky.app/profile/{handle}/post/{rkey}", rec.get("text") or "",
                                      handle, rec.get("createdAt") or post.get("indexedAt"))
            return n

        async def lemmy():
            d = await self._json(client, "https://lemmy.world/api/v3/search",
                                 {"q": q, "type_": "Posts", "sort": "New", "limit": 50})
            n = 0
            for x in d.get("posts") or []:
                post, comm = x.get("post") or {}, x.get("community") or {}
                n += self._add_social("Lemmy", post.get("ap_id") or post.get("url"),
                                      (post.get("name") or "") + ". " + (post.get("body") or ""), comm.get("name") or "",
                                      post.get("published"))
            return n

        async def reddit():
            d = await self._json(client, "https://www.reddit.com/search.json",
                                 {"q": q, "sort": "new", "t": "year", "limit": 50})
            n = 0
            for c in (d.get("data") or {}).get("children") or []:
                x = c.get("data") or {}
                n += self._add_social("Reddit", "https://www.reddit.com" + (x.get("permalink") or ""),
                                      (x.get("title") or "") + ". " + (x.get("selftext") or ""),
                                      "r/" + (x.get("subreddit") or ""), x.get("created_utc"))
            return n

        async def hackernews():
            a = int(datetime.strptime(self.p["date_from"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
            d = await self._json(client, "https://hn.algolia.com/api/v1/search_by_date",
                                 {"query": q, "tags": "story", "numericFilters": f"created_at_i>{a}", "hitsPerPage": 50})
            n = 0
            for x in d.get("hits") or []:
                n += self._add_social("Hacker News", f"https://news.ycombinator.com/item?id={x.get('objectID')}",
                                      x.get("title") or "", x.get("author") or "", x.get("created_at_i"),
                                      {"link": x.get("url")})
            return n

        async def peertube():
            d = await self._json(client, "https://sepiasearch.org/api/v1/search/videos",
                                 {"search": q, "sort": "-publishedAt", "count": 50,
                                  "startDate": self.p["date_from"] + "T00:00:00Z"})
            n = 0
            for v in d.get("data") or []:
                ch = (v.get("channel") or {}).get("displayName") or ""
                n += self._add_social("PeerTube", v.get("url"), (v.get("name") or "") + ". " + (v.get("description") or ""),
                                      ch, v.get("publishedAt"))
            return n

        jobs = {"Mastodon": mastodon, "Bluesky": bluesky, "Lemmy": lemmy, "Reddit": reddit,
                "Hacker News": hackernews, "PeerTube": peertube}
        if not tags:
            jobs.pop("Mastodon")

        async def run(name, fn):
            try:
                counts[name] = await fn()
            except Exception as exc:  # noqa: BLE001 - one network down must not stop the others
                errors[name] = str(exc)[:60] or type(exc).__name__
        await asyncio.gather(*(run(k, f) for k, f in jobs.items()))
        total = sum(counts.values())
        st.update(status="error" if errors and not counts else "done", count=total, networks=counts, errors=errors)

    async def search_gdelt(self, client: httpx.AsyncClient) -> None:
        st = self.step("gdelt", "gdelt")
        query = gdelt_query(self.p)
        if not query:
            st.update(status="skipped", error="keywords too short")
            return
        today = datetime.now(timezone.utc).date()
        oldest = today - timedelta(days=GDELT_DAYS - 1)
        d_from = max(datetime.strptime(self.p["date_from"], "%Y-%m-%d").date(), oldest)
        d_to = datetime.strptime(self.p["date_to"], "%Y-%m-%d").date()
        if d_to < oldest:
            st.update(status="skipped", error="older than 3 months")
            return
        if d_from > datetime.strptime(self.p["date_from"], "%Y-%m-%d").date():
            st["note"] = "3 months"
        base = {"query": query, "mode": "ArtList", "format": "json", "maxrecords": "250"}
        # the most relevant over the whole period, then the newest of each piece of the period
        span = (d_to - d_from).days + 1
        pieces = min(GDELT_MAX_CHUNKS, max(1, -(-span // GDELT_CHUNK_DAYS)))
        step = -(-span // pieces)
        windows = [(d_from, d_to, "HybridRel")]
        for k in range(pieces):
            a = d_from + timedelta(days=k * step)
            b = min(d_to, a + timedelta(days=step - 1))
            if a <= d_to:
                windows.append((a, b, "DateDesc"))
        st["pieces"] = len(windows)
        n, seen = 0, set()
        for w_from, w_to, sort in windows:
            data, err = await gdelt.get(client, {**base, "sort": sort,
                                                 "startdatetime": w_from.strftime("%Y%m%d000000"),
                                                 "enddatetime": w_to.strftime("%Y%m%d235959")})
            if err:
                st["error"] = err
            else:
                st.pop("error", None)
            if data is None:
                continue
            for a in data.get("articles") or []:
                url = a.get("url")
                if not url or url in seen:
                    continue
                seen.add(url)
                domain = _domain(url)
                src = self.source_for(domain)
                try:
                    ts = datetime.strptime(a.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
                except ValueError:
                    ts = time.time()
                country = GDELT_COUNTRIES.get((a.get("sourcecountry") or "").lower())
                self.add({"url": url, "title": (a.get("title") or "").strip(), "summary": "",
                          "image": a.get("socialimage") or None, "published": ts,
                          "lang": GDELT_LANGS.get((a.get("language") or "").lower(), (src or {}).get("lang")),
                          "source_name": (src or {}).get("name") or domain, "source_id": (src or {}).get("id"),
                          "domain": domain, "country": (src or {}).get("country") or country,
                          "country_name": a.get("sourcecountry")}, "gdelt")
                n += 1
            st["count"] = n
        st.update(status="done" if n or not st.get("error") else "error", count=n)

    async def search_wikipedia(self, client: httpx.AsyncClient) -> None:
        st = self.step("wikipedia", "wikipedia")
        lang = self.p["lang"] if self.p["lang"] in ("fr", "en", "de", "es", "it") else "en"
        term = " ".join(x for x in (self.p["exact"], self.p["all"], self.p["any"]) if x)
        headers = {"User-Agent": USER_AGENT}
        try:
            r = await client.get(f"https://{lang}.wikipedia.org/w/api.php", headers=headers,
                                 params={"action": "query", "list": "search", "srsearch": term, "srlimit": 3,
                                         "format": "json"})
            hits = r.json().get("query", {}).get("search", [])
            if not hits:
                st.update(status="done", count=0)
                return
            title = hits[0]["title"]
            r = await client.get(f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote_plus(title.replace(' ', '_'))}",
                                 headers=headers)
            s = r.json()
            self.context = {"title": s.get("title") or title, "extract": s.get("extract") or "",
                            "url": (s.get("content_urls") or {}).get("desktop", {}).get("page")
                            or f"https://{lang}.wikipedia.org/wiki/{quote_plus(title.replace(' ', '_'))}",
                            "image": (s.get("thumbnail") or {}).get("source"),
                            "others": [{"title": h["title"], "url": f"https://{lang}.wikipedia.org/wiki/{quote_plus(h['title'].replace(' ', '_'))}"}
                                       for h in hits[1:]]}
            st.update(status="done", count=1)
        except Exception as exc:
            st.update(status="error", error=type(exc).__name__)

    # -- after the search --------------------------------------------------------------
    def dedupe(self) -> None:
        by_url, by_title, out = {}, {}, []
        order = {"local": 0, "outlets": 1, "gdelt": 2}   # keep the version with the most information
        for it in sorted(self.items, key=lambda x: order.get(x["engines"][0], 2)):
            ku = normalise_url(it["url"])
            kt = (fold(it["title"])[:90], it.get("domain") or it.get("source_name"))
            first = by_url.get(ku) or by_title.get(kt)
            if first:
                for e in it["engines"]:
                    if e not in first["engines"]:
                        first["engines"].append(e)
                if not first.get("image") and it.get("image"):
                    first["image"] = it["image"]
                if first.get("via_google") and not it.get("via_google"):
                    first.update(url=it["url"], via_google=False)
                continue
            by_url[ku], by_title[kt] = it, it
            out.append(it)
        self.items = [it for it in out if it["title"] and matches_loose(it, self.p)]

    async def translate(self) -> None:
        target = self.p["lang"]
        todo = [it for it in self.items if (it.get("lang") or "") != target]
        if not (self.p["translate"] and todo and self.translator.enabled):
            return
        st = self.step("translate", "translate")
        todo.sort(key=lambda it: -it["published"])
        todo = todo[:MAX_TRANSLATED]
        by_lang = defaultdict(list)
        for it in todo:
            by_lang[it.get("lang") or "auto"].append(it)
        n = 0
        for lang, items in by_lang.items():
            res = await self.translator.translate([it["title"] for it in items], target, lang)
            for it, tr in zip(items, res):
                if tr and tr.strip() != it["title"].strip():
                    it["title_tr"] = tr
                    n += 1
            st["count"] = n
        st.update(status="error" if self.translator.last_error and not n else "done",
                  error=self.translator.last_error if not n else None)

    def classify(self) -> None:
        for i, it in enumerate(self.items):
            it["id"] = i
            src = self.smap.get(it.get("source_id")) if it.get("source_id") else None
            country = it.get("country")
            if it.get("social"):
                it["group"] = "social"
            elif country and country != self.home_country:
                it["group"] = "foreign"
            elif src:
                it["group"] = src.get("camp") or "other"
            else:
                it["group"] = "other"
            if src:
                it["camp"] = src.get("camp")
                ind = src.get("independence") or {}
                it["score"] = ind.get("score")
                it["score_confidence"] = ind.get("confidence")

    def events(self) -> list[dict]:
        docs = [{"id": it["id"], "title": it.get("title_tr") or it["title"], "summary": it.get("summary") or "",
                 "source_id": it.get("domain") or it["source_name"], "published": it["published"]}
                for it in self.items]
        topics = clustering.cluster(docs, threshold=0.28, event_threshold=0.12)
        out = []
        for t in topics:
            members = [self.items[i] for i in t.article_ids]
            if len({m.get("domain") or m["source_name"] for m in members}) < 2:
                continue   # an "event" told by one outlet only is just a series of its articles
            members.sort(key=lambda it: it["published"])
            # headline: the member closest to the others (most shared words), preferring the interface language
            bag = Counter()
            toks = {}
            for m in members:
                toks[m["id"]] = set(tokens(m.get("title_tr") or m["title"]))
                bag.update(toks[m["id"]])
            best = max(members, key=lambda m: (sum(bag[w] for w in toks[m["id"]]) / (1 + len(toks[m["id"]]) ** 0.5),
                                               m.get("lang") == self.p["lang"]))
            groups = Counter(m["group"] for m in members)
            out.append({"title": best.get("title_tr") or best["title"], "first_ts": members[0]["published"],
                        "last_ts": members[-1]["published"], "articles": [m["id"] for m in members],
                        "groups": dict(groups), "outlets": len({m.get("domain") or m["source_name"] for m in members}),
                        "countries": sorted({m["country"] for m in members if m.get("country")})})
        out.sort(key=lambda e: -e["first_ts"])
        return out

    def summary(self) -> dict:
        tl = defaultdict(Counter)
        outlets: dict[str, dict] = {}
        countries = Counter()
        names = Counter()
        query_words = {stem(fold(w)) for t in _terms(" ".join([self.p["all"], self.p["exact"], self.p["any"]]))
                       for w in t.split()}
        for it in self.items:
            day = datetime.fromtimestamp(it["published"], timezone.utc).strftime("%Y-%m-%d")
            tl[day][it["group"]] += 1
            key = it.get("source_id") or it.get("domain") or it["source_name"]
            o = outlets.setdefault(key, {"name": it["source_name"], "domain": it.get("domain"),
                                         "source_id": it.get("source_id"), "group": it["group"],
                                         "country": it.get("country"), "score": it.get("score"), "count": 0,
                                         "first_ts": it["published"], "last_ts": it["published"]})
            o["count"] += 1
            o["first_ts"] = min(o["first_ts"], it["published"])
            o["last_ts"] = max(o["last_ts"], it["published"])
            countries[it.get("country") or "?"] += 1
            seen = set()
            for noun in proper_nouns(". " + (it.get("title_tr") or it["title"]) + ". " + (it.get("summary") or "")):
                k = stem(fold(noun))
                if k in query_words or k in seen:
                    continue
                seen.add(k)
                names[noun] += 1
        days = []
        a = datetime.strptime(self.p["date_from"], "%Y-%m-%d")
        b = datetime.strptime(self.p["date_to"], "%Y-%m-%d")
        while a <= b:
            k = a.strftime("%Y-%m-%d")
            days.append({"day": k, **{g: tl[k].get(g, 0) for g in GROUPS}})
            a += timedelta(days=1)
        return {
            "timeline": days,
            "outlets": sorted(outlets.values(), key=lambda o: -o["count"]),
            "countries": [{"code": c, "count": n} for c, n in countries.most_common()],
            "names": [{"name": n, "count": c} for n, c in names.most_common(25) if c >= 2],
            "groups": dict(Counter(it["group"] for it in self.items)),
        }

    def trim(self) -> int:
        """Keep the investigation readable: at most MAX_SOCIAL network posts and MAX_RESULTS in all. Articles from
        the outlets Counterpoint knows are kept first, then the most recent."""
        social = sorted((it for it in self.items if it.get("social")), key=lambda it: -it["published"])
        rest = [it for it in self.items if not it.get("social")]
        rest.sort(key=lambda it: (not it.get("source_id"), -it["published"]))
        keep = rest[:MAX_RESULTS - min(len(social), MAX_SOCIAL)]
        keep += social[:MAX_RESULTS - len(keep)][:MAX_SOCIAL]
        dropped = len(self.items) - len(keep)
        self.items = sorted(keep, key=lambda it: -it["published"])
        return dropped

    def refine(self, summary: dict, events: list[dict], trimmed: int) -> dict | None:
        """Narrower searches to propose when there are many results: a word to add, a shorter period, a group."""
        n = len(self.items)
        if n < REFINE_FROM and not trimmed:
            return None
        words = [x["name"] for x in summary.get("names", [])[:8]]
        days = summary.get("timeline") or []
        periods = []
        if len(days) > 10:
            size = 7 if len(days) <= 70 else 30
            chunks = [days[i:i + size] for i in range(0, len(days), size)]
            scored = []
            for c in chunks:
                count = sum(sum(v for k, v in d.items() if k != "day") for d in c)
                if count:
                    scored.append({"from": c[0]["day"], "to": c[-1]["day"], "count": count})
            periods = sorted(scored, key=lambda x: -x["count"])[:4]
            periods.sort(key=lambda x: x["from"])
        return {"total": n, "trimmed": trimmed, "words": words, "periods": periods, "events": len(events)}

    async def run(self) -> dict:
        p = self.p
        countries = []
        if p["google"]:
            countries.append(self.home_country)
        if p["foreign"]:
            wanted = list(p["countries"]) or list(DEFAULT_FOREIGN)
            if p["auto_countries"]:
                wanted = detect_countries(p, self.home_country) + wanted
            for c in wanted:
                if c not in countries and c in COUNTRIES:
                    countries.append(c)
        countries = countries[:MAX_EDITIONS + (1 if p["google"] else 0)]
        async with make_client() as client:
            sem = asyncio.Semaphore(4)
            jobs = []
            if p["local"]:
                jobs.append(self.search_local())
            jobs += [self.search_google(c, client, sem) for c in countries]
            if p["gdelt"]:
                jobs.append(self.search_gdelt(client))
            if p["wikipedia"]:
                jobs.append(self.search_wikipedia(client))
            if p["searx"]:
                jobs.append(self.search_searx(client))
            if p["outlets"]:
                jobs.append(self.search_outlets(client))
            if p["social"]:
                jobs.append(self.search_social(client))
            await asyncio.gather(*jobs, return_exceptions=True)
        for st in self.steps:
            if st["status"] == "running":
                st["status"] = "error"
        found = len(self.items)
        self.dedupe()
        trimmed = self.trim()
        await self.translate()
        self.classify()
        events = await asyncio.to_thread(self.events)
        summary = await asyncio.to_thread(self.summary)
        refine = self.refine(summary, events, trimmed)
        self.status = "done"
        return {"params": p, "steps": self.steps, "found": found, "trimmed": trimmed, "refine": refine,
                "articles": self.items, "events": events,
                "context": self.context, "seconds": round(time.time() - self.started, 1), **summary}


def matches_loose(item: dict, p: dict) -> bool:
    """Drop results that contain an excluded word (search engines do not always honour exclusions)."""
    text = fold(item["title"] + " " + (item.get("summary") or ""))
    return not any(fold(t) in text for t in _terms(p["none"]))


# -- jobs ---------------------------------------------------------------------------------------
class Investigations:
    """Runs investigations in the background and keeps them (they are "case files")."""

    def __init__(self, engine, translator):
        self.engine = engine
        self.translator = translator
        self.running: dict[int, Investigation] = {}
        self.last_reused = False
        self._gate: asyncio.Semaphore | None = None   # one investigation at a time, the others wait their turn
        engine.db.execute("""CREATE TABLE IF NOT EXISTS investigations (
            id INTEGER PRIMARY KEY, created REAL, name TEXT, params TEXT, result TEXT, status TEXT)""")

    REUSE_S = 6 * 3600

    def same_recent(self, p: dict) -> int | None:
        """An identical search run less than 6 hours ago (or still running): its result is reused."""
        want = {k: v for k, v in p.items() if k != "name"}
        for r in self.engine.db.query("SELECT id, params, status, result IS NOT NULL AS has FROM investigations "
                                      "WHERE created > ? ORDER BY created DESC", (time.time() - self.REUSE_S,)):
            if r["id"] not in self.running and not (r["status"] == "done" and r["has"]):
                continue
            if {k: v for k, v in json.loads(r["params"]).items() if k != "name"} == want:
                return r["id"]
        return None

    def start(self, params: dict, force: bool = False) -> int:
        p = clean_params(params, self.engine.country)
        if not force:
            same = self.same_recent(p)
            if same:
                self.last_reused = True
                return same
        self.last_reused = False
        name = p["name"] or describe(p)
        cur = self.engine.db.execute("INSERT INTO investigations(created, name, params, status) VALUES(?,?,?,?)",
                                     (time.time(), name, json.dumps(p, ensure_ascii=False), "running"))
        inv_id = cur.lastrowid
        inv = Investigation(self.engine, self.translator, p)
        self.running[inv_id] = inv

        async def go():
            if self._gate is None:
                self._gate = asyncio.Semaphore(1)
            wait = None
            if self._gate.locked():
                wait = inv.step("queue", "queue")
            try:
                async with self._gate:
                    if wait:
                        inv.steps.remove(wait)
                    result = await inv.run()
                status = "done"
            except Exception as exc:   # keep the case file, say what went wrong
                log.exception("investigation %s failed", inv_id)
                result = {"params": p, "steps": inv.steps, "error": f"{type(exc).__name__}: {exc}"}
                status = "error"
            self.engine.db.execute("UPDATE investigations SET result=?, status=? WHERE id=?",
                                   (json.dumps(result, ensure_ascii=False), status, inv_id))
            self.running.pop(inv_id, None)

        asyncio.get_running_loop().create_task(go())
        return inv_id

    def get(self, inv_id: int) -> dict | None:
        if inv_id in self.running:
            inv = self.running[inv_id]
            return {"id": inv_id, "status": "running", "name": inv.p["name"] or describe(inv.p),
                    "params": inv.p, "steps": inv.steps, "found": len(inv.items),
                    "seconds": round(time.time() - inv.started)}
        rows = self.engine.db.query("SELECT * FROM investigations WHERE id=?", (inv_id,))
        if not rows:
            return None
        r = rows[0]
        result = json.loads(r["result"]) if r["result"] else {}
        status = r["status"] if r["result"] else "lost"   # app restarted during the search
        return {"id": r["id"], "created": r["created"], "name": r["name"], "status": status,
                **{"params": json.loads(r["params"])}, **result}

    def list(self) -> list[dict]:
        rows = self.engine.db.query("SELECT id, created, name, params, status, "
                                    "json_extract(result, '$.found') AS found, "
                                    "json_array_length(json_extract(result, '$.articles')) AS kept "
                                    "FROM investigations ORDER BY created DESC LIMIT 100")
        for r in rows:
            r["params"] = json.loads(r["params"])
            if r["id"] in self.running:
                r["status"] = "running"
        return rows

    def rename(self, inv_id: int, name: str) -> None:
        self.engine.db.execute("UPDATE investigations SET name=? WHERE id=?", (name.strip()[:120], inv_id))

    def delete(self, inv_id: int) -> None:
        self.engine.db.execute("DELETE FROM investigations WHERE id=?", (inv_id,))
