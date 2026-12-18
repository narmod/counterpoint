""""Seen from the country concerned": the local press of the country a story is about.

The country is detected from the names quoted in the topic (country, capital,
nationality). Its press is then searched through the Google News edition of that
country, with the proper nouns of the story as query (names rarely change across
languages). Results are fetched on demand and cached for an hour.
"""
from __future__ import annotations

import time
from collections import Counter
from urllib.parse import quote_plus

from .fetcher import fetch_feed, make_client
from .text import fold, proper_nouns

# code: (Google News hl, gl, ceid, words that identify the country in FR/EN texts)
COUNTRIES = {
    "US": ("en-US", "US", "US:en", "États-Unis Etats-Unis américain américaine américains Washington Trump Biden United States American America"),
    "GB": ("en-GB", "GB", "GB:en", "Royaume-Uni britannique britanniques Londres Angleterre Starmer United Kingdom British Britain London England"),
    "DE": ("de", "DE", "DE:de", "Allemagne allemand allemande allemands Berlin Germany German Merz Bundestag"),
    "IT": ("it", "IT", "IT:it", "Italie italien italienne italiens Rome Meloni Italy Italian"),
    "ES": ("es", "ES", "ES:es", "Espagne espagnol espagnole espagnols Madrid Sánchez Spain Spanish"),
    "BE": ("fr", "BE", "BE:fr", "Belgique belge belges Bruxelles Belgium Belgian Brussels"),
    "CH": ("fr", "CH", "CH:fr", "Suisse suisses Berne Genève Switzerland Swiss Geneva"),
    "CA": ("fr-CA", "CA", "CA:fr", "Canada canadien canadienne canadiens Québec Ottawa Montréal Canadian"),
    "UA": ("uk", "UA", "UA:uk", "Ukraine ukrainien ukrainienne ukrainiens Kiev Kyiv Zelensky Ukrainian"),
    "RU": ("ru", "RU", "RU:ru", "Russie russe russes Moscou Poutine Kremlin Russia Russian Moscow Putin"),
    "IL": ("he", "IL", "IL:he", "Israël israélien israélienne israéliens Tel-Aviv Netanyahou Netanyahu Israel Israeli"),
    "PS": ("ar", "PS", "PS:ar", "Palestine palestinien palestinienne palestiniens Gaza Cisjordanie Hamas Palestinian West Bank"),
    "LB": ("ar", "LB", "LB:ar", "Liban libanais libanaise Beyrouth Hezbollah Lebanon Lebanese Beirut"),
    "IR": ("fa", "IR", "IR:fa", "Iran iranien iranienne iraniens Téhéran Tehran Iranian"),
    "SY": ("ar", "SY", "SY:ar", "Syrie syrien syrienne syriens Damas Syria Syrian Damascus"),
    "TR": ("tr", "TR", "TR:tr", "Turquie turc turque turcs Ankara Istanbul Erdogan Turkey Turkish"),
    "CN": ("zh-CN", "CN", "CN:zh-Hans", "Chine chinois chinoise chinois Pékin Beijing Xi China Chinese"),
    "TW": ("zh-TW", "TW", "TW:zh-Hant", "Taïwan taïwanais Taipei Taiwan Taiwanese"),
    "JP": ("ja", "JP", "JP:ja", "Japon japonais japonaise Tokyo Japan Japanese"),
    "KR": ("ko", "KR", "KR:ko", "Corée sud-coréen Séoul Korea Korean Seoul"),
    "IN": ("en-IN", "IN", "IN:en", "Inde indien indienne indiens New Delhi Modi India Indian"),
    "BR": ("pt-BR", "BR", "BR:pt-419", "Brésil brésilien brésilienne Brasilia Lula Brazil Brazilian"),
    "AR": ("es-419", "AR", "AR:es-419", "Argentine argentin argentine Buenos Aires Milei Argentina Argentinian"),
    "MX": ("es-419", "MX", "MX:es-419", "Mexique mexicain mexicaine Mexico Mexican"),
    "VE": ("es-419", "VE", "VE:es-419", "Venezuela vénézuélien vénézuélienne Caracas Maduro Venezuelan"),
    "DZ": ("fr", "DZ", "DZ:fr", "Algérie algérien algérienne algériens Alger Tebboune Algeria Algerian"),
    "MA": ("fr", "MA", "MA:fr", "Maroc marocain marocaine marocains Rabat Morocco Moroccan"),
    "TN": ("fr", "TN", "TN:fr", "Tunisie tunisien tunisienne Tunis Tunisia Tunisian"),
    "SN": ("fr", "SN", "SN:fr", "Sénégal sénégalais sénégalaise Dakar Senegal Senegalese"),
    "CI": ("fr", "CI", "CI:fr", "Côte d'Ivoire ivoirien ivoirienne Abidjan Ivorian"),
    "ML": ("fr", "ML", "ML:fr", "Mali malien malienne Bamako Malian"),
    "EG": ("ar", "EG", "EG:ar", "Égypte égyptien égyptienne Le Caire Egypt Egyptian Cairo"),
    "SA": ("ar", "SA", "SA:ar", "Arabie saoudite saoudien saoudienne Riyad Saudi Arabia Riyadh"),
    "PL": ("pl", "PL", "PL:pl", "Pologne polonais polonaise Varsovie Poland Polish Warsaw"),
    "NL": ("nl", "NL", "NL:nl", "Pays-Bas néerlandais néerlandaise Amsterdam La Haye Netherlands Dutch"),
    "PT": ("pt-PT", "PT", "PT:pt-150", "Portugal portugais portugaise Lisbonne Portuguese Lisbon"),
    "GR": ("el", "GR", "GR:el", "Grèce grec grecque grecs Athènes Greece Greek Athens"),
    "HU": ("hu", "HU", "HU:hu", "Hongrie hongrois hongroise Budapest Orban Hungary Hungarian"),
    "AU": ("en-AU", "AU", "AU:en", "Australie australien australienne Canberra Sydney Australia Australian"),
    "ZA": ("en-ZA", "ZA", "ZA:en", "Afrique du Sud sud-africain Pretoria Johannesburg South Africa"),
    "FR": ("fr", "FR", "FR:fr", "France français française Paris Macron French"),
}

def google_edition(country: str) -> tuple[str, str, str]:
    """Google News (hl, gl, ceid) of a country; the US edition for countries Google has no edition for."""
    hl, gl, ceid, _ = COUNTRIES.get(country) or COUNTRIES["US"]
    return hl, gl, ceid


def home_language(country: str) -> str:
    return (COUNTRIES.get(country) or COUNTRIES["US"])[0].split("-")[0]


_INDEX: dict[str, str] = {}
for _code, (*_, _words) in COUNTRIES.items():
    for _w in _words.split():
        _INDEX.setdefault(fold(_w), _code)

GENERIC = {fold(w) for w in """Union européenne Europe européen européens européennes Vingt-Sept Etat Etats
    Gouvernement Président Ministre Premier Parlement Assemblée Sénat Conseil Commission ONU OTAN NATO UE EU""".split()}

_cache: dict[tuple, tuple[float, dict]] = {}


def detect_country(articles: list[dict], home_country: str = "FR") -> str | None:
    """Most quoted foreign country in a topic (needs at least 2 mentions)."""
    counts: Counter = Counter()
    for a in articles:
        text = (a.get("title") or "") + ". " + (a.get("summary") or "")
        seen = set()
        for noun in proper_nouns(text) + text.split():
            code = _INDEX.get(fold(noun.strip(".,;:!?«»\"'()")))
            if code and code != home_country and code not in seen:
                counts[code] += 1
                seen.add(code)
    if not counts:
        return None
    code, n = counts.most_common(1)[0]
    return code if n >= 2 else None


def query_terms(articles: list[dict], country: str, n: int = 3) -> list[str]:
    """Proper nouns of the story, without the country's own name (too broad)."""
    words = COUNTRIES[country][3].split()
    country_names = {fold(words[0]), fold(words[-1])} | {fold(w) for w in words if w[0].islower()}
    c: Counter = Counter()
    for a in articles:
        for noun in set(proper_nouns((a.get("title") or "") + ". " + (a.get("summary") or ""))):
            f = fold(noun)
            if f in country_names or f in GENERIC or (f in _INDEX and _INDEX[f] != country):
                continue
            c[noun] += 1
    return [w for w, _ in c.most_common(n)]


def google_news_url(terms: list[str], country: str) -> str:
    hl, gl, ceid, _ = COUNTRIES[country]
    q = " ".join(f'"{t}"' if " " in t else t for t in terms) + " when:3d"
    return f"https://news.google.com/rss/search?q={quote_plus(q)}&hl={hl}&gl={gl}&ceid={ceid}"


def _split_source(item: dict) -> dict:
    """Google News titles end with " - Outlet name"."""
    if item.get("source_name"):
        title, outlet = item["title"], item["source_name"]
    else:
        title, _, outlet = item["title"].rpartition(" - ")
    return {"title": title or item["title"], "source_name": outlet if title else None,
            "url": item["url"], "published": item["published"]}


async def seen_from_abroad(topic_id: int, articles: list[dict], home_country: str = "FR") -> dict:
    country = detect_country(articles, home_country)
    if not country:
        return {"country": None, "articles": []}
    terms = query_terms(articles, country)
    if not terms:
        return {"country": country, "articles": [], "terms": []}
    key = (topic_id, country, tuple(terms))
    if key in _cache and time.time() - _cache[key][0] < 3600:
        return _cache[key][1]
    url = google_news_url(terms, country)
    async with make_client() as client:
        res = await fetch_feed(client, url)
    items = res.get("items") or []
    lang = COUNTRIES[country][0].split("-")[0]
    out = {"country": country, "terms": terms, "lang": lang, "query_url": url,
           "articles": [_split_source(i) for i in items[:12]],
           "error": res.get("error")}
    _cache[key] = (time.time(), out)
    return out
