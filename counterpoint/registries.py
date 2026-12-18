"""More sources on who owns and who controls the media, beyond the French dataset.

- State Media Monitor (Media and Journalism Research Center), global dataset of state and public media,
  CC BY 4.0: https://statemediamonitor.com — tells whether a public or state outlet is editorially independent
  or controlled by the government. Downloaded once a month from Zenodo.
- Wikidata (CC0): "owned by" (P127) and "parent organization" (P749) of an outlet, found from its official
  website (P856). Used for the outlets the French dataset does not cover (foreign outlets mostly). Asked in small
  batches with a pause between them, and kept 30 days.

Both are cached in the data folder: nothing is downloaded again before the cache is old.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .text import fold

log = logging.getLogger(__name__)
UA = "Counterpoint (https://github.com/narmod/counterpoint)"
MONTH = 30 * 86400

SMM_RECORD = "https://zenodo.org/api/records/23863495"   # State Media Monitor Global Dataset (newest version is followed)
SMM_FILE = "SMM_Global_Dataset_2026.csv"
SMM_CREDIT = {"name": "State Media Monitor (MJRC), CC BY 4.0", "url": "https://statemediamonitor.com"}
SMM_INDEPENDENT = {"IP", "ISF", "ISFM", "ISM"}

WD_SPARQL = "https://query.wikidata.org/sparql"
WD_CREDIT = {"name": "Wikidata (CC0)", "url": "https://www.wikidata.org"}
WD_BATCH = 15          # outlets per query
WD_PAUSE = 5.0         # seconds between two queries

ISO3 = {"FR": "FRA", "US": "USA", "GB": "GBR", "DE": "DEU", "CH": "CHE", "BE": "BEL", "TN": "TUN", "RU": "RUS",
        "NL": "NLD", "ES": "ESP", "UA": "UKR", "SV": "SLV", "QA": "QAT", "PE": "PER", "IT": "ITA", "IN": "IND",
        "IL": "ISR", "EG": "EGY", "CA": "CAN", "BR": "BRA", "AT": "AUT", "PT": "PRT", "PL": "POL", "SE": "SWE",
        "NO": "NOR", "DK": "DNK", "FI": "FIN", "IE": "IRL", "LU": "LUX", "GR": "GRC", "HU": "HUN", "CZ": "CZE",
        "RO": "ROU", "BG": "BGR", "HR": "HRV", "SI": "SVN", "SK": "SVK", "MA": "MAR", "DZ": "DZA", "SN": "SEN",
        "CI": "CIV", "CN": "CHN", "JP": "JPN", "TR": "TUR", "IR": "IRN", "AU": "AUS", "MX": "MEX", "AR": "ARG"}

# Wikidata classes of owners -> the kinds the score knows
WD_STATE = {"Q7188", "Q327333", "Q2659904", "Q6501447", "Q1802419", "Q20857065", "Q1752346", "Q105062392"}
WD_NON_PROFIT = {"Q157031", "Q163740", "Q48204", "Q708676", "Q1530022", "Q7210356", "Q15911314"}
WD_COOP = {"Q4539", "Q1194970", "Q6955207"}
WD_PUBLIC_BROADCASTER = {"Q1126006", "Q15265344"}


def _compact(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", fold(s or ""))


def _cache_read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def _cache_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), "utf-8")


# ------------------------------------------------------------------------------------------- State Media Monitor
class StateMedia:
    def __init__(self, cache_dir: Path):
        self.cache = cache_dir / "state_media.json"
        self.rows: list[dict] = []
        self.updated = 0.0

    def load(self, client: httpx.Client | None = None) -> None:
        raw = _cache_read(self.cache)
        if not raw or time.time() - raw.get("fetched", 0) > MONTH:
            raw = self._download(client) or raw
        if raw:
            self.updated = raw.get("fetched", 0)
            self.rows = [r for r in raw["rows"] if r.get("status_2026", "Active") != "Removed"]

    def _download(self, client: httpx.Client | None) -> dict | None:
        own = client is None
        client = client or httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": UA})
        try:
            rec = client.get(SMM_RECORD).raise_for_status().json()
            files = {f["key"]: f["links"]["self"] for f in rec.get("files", [])}
            name = next((k for k in files if k.startswith("SMM_Global_Dataset_") and k.endswith(".csv")
                         and "codebook" not in k), SMM_FILE)
            text = client.get(files.get(name) or f"{SMM_RECORD}/files/{name}/content").raise_for_status().text
        except Exception as exc:  # noqa: BLE001 - offline: keep the cache
            log.warning("State Media Monitor unavailable: %s", exc)
            return None
        finally:
            if own:
                client.close()
        rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
        latest = sorted([k for k in rows[0] if k.startswith("class_")])[-1] if rows else "class_2026"
        keep = []
        for r in rows:
            keep.append({"id": r.get("smm_id"), "iso3": r.get("iso3"), "entity": r.get("entity"),
                         "assets": r.get("main_assets") or "", "class": r.get(latest) or "",
                         "status_2026": r.get("status_2026") or "", "url": r.get("profile_url") or "",
                         "year": latest.removeprefix("class_")})
        raw = {"fetched": time.time(), "rows": keep}
        _cache_write(self.cache, raw)
        log.info("State Media Monitor: %d entries", len(keep))
        return raw

    def match(self, source: dict) -> dict | None:
        """The State Media Monitor entry of an outlet: by id in the catalogue (state_media: SMM-0010), or by name."""
        if not self.rows:
            return None
        want = source.get("state_media")
        if want:
            return next((r for r in self.rows if r["id"] == want), None)
        iso = ISO3.get((source.get("country") or "").upper())
        if not iso:
            return None
        names = {_compact(source.get("name")), _compact(source.get("ownership_name"))} - {""}
        host = (urlparse(source.get("site") or "").hostname or "").removeprefix("www.").split(".")[0]
        if len(host) >= 3:
            names.add(_compact(host))
        for r in (r for r in self.rows if r["iso3"] == iso and r["class"] in ("SC", "CaPu", "CaPr", *SMM_INDEPENDENT)):
            keys = {_compact(r["entity"])}
            keys.update(_compact(m) for m in re.findall(r"\(([^)]+)\)", r["entity"]))
            for part in re.split(r"[;|,:]| and ", re.sub(r"\([^)]*\)", "", r["assets"])):
                keys.add(_compact(part))
            keys.discard("")
            if names & keys or any(len(n) >= 6 and _compact(r["entity"]).startswith(n) for n in names):
                return r
        return None


# ------------------------------------------------------------------------------------------- Wikidata
def _site_values(site: str) -> list[str]:
    host = (urlparse(site or "").hostname or "").removeprefix("www.")
    if not host:
        return []
    return [f"<{p}{w}{host}{t}>" for p in ("https://", "http://") for w in ("", "www.") for t in ("", "/")]


QUERY = """SELECT ?site ?item ?itemLabel ?owner ?ownerLabel ?ownerType ?net ?parent ?parentLabel ?parentType
       ?up ?upLabel ?upType ?upNet WHERE {
  VALUES ?site { %s }
  ?item wdt:P856 ?site .
  OPTIONAL { ?item p:P127 ?os . ?os ps:P127 ?owner . FILTER NOT EXISTS { ?os pq:P582 ?end }
             OPTIONAL { ?owner wdt:P31 ?ownerType } OPTIONAL { ?owner wdt:P2218 ?net }
             OPTIONAL { ?owner wdt:P127|wdt:P749 ?up . OPTIONAL { ?up wdt:P31 ?upType } OPTIONAL { ?up wdt:P2218 ?upNet } } }
  OPTIONAL { ?item wdt:P749 ?parent . OPTIONAL { ?parent wdt:P31 ?parentType } }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "fr,en". }
}"""


STATE_WORDS = ("federation wallonie", "gouvernement", "government", "ministere", "ministry", "departement du",
               "department for", "department of", "republique", "republic", "etat ", "state of", "communaute francaise")
TRUST_WORDS = ("fondation", "foundation", "trust", "association", "stiftung", "fundacion")


def _kind(types: set[str], net: float | None, name: str = "") -> str:
    if "Q5" in types:
        return "billionaire" if (net or 0) >= 1e9 else "person"
    f = fold(name)
    if types & WD_STATE or types & WD_PUBLIC_BROADCASTER or any(w in f for w in STATE_WORDS):
        return "state"
    if any(w in f for w in TRUST_WORDS) and not types & WD_COOP:
        return "non_profit"
    if types & WD_COOP:
        return "cooperative"
    if types & WD_NON_PROFIT:
        return "non_profit"
    return "company"


class Wikidata:
    def __init__(self, cache_dir: Path):
        self.cache = cache_dir / "wikidata_owners.json"
        self.data: dict[str, dict] = {}       # source id -> {"item", "label", "owners": [...], "checked"}

    def load(self) -> None:
        raw = _cache_read(self.cache) or {}
        self.data = raw.get("sources", {})

    def get(self, source_id: str) -> dict | None:
        d = self.data.get(source_id)
        return d if d and d.get("owners") else None

    def due(self, sources: list[dict]) -> list[dict]:
        now = time.time()
        return [s for s in sources if s.get("site") and now - (self.data.get(s["id"]) or {}).get("checked", 0) > MONTH]

    def refresh(self, sources: list[dict], client: httpx.Client | None = None, max_batches: int = 4) -> int:
        """Look up the outlets not checked for a month, a few small batches at a time (the rest waits for
        the next run). Returns the number of outlets looked up."""
        todo = self.due(sources)[: WD_BATCH * max_batches]
        if not todo:
            return 0
        own = client is None
        client = client or httpx.Client(timeout=60, headers={"User-Agent": UA,
                                                             "Accept": "application/sparql-results+json"})
        done = 0
        try:
            for i in range(0, len(todo), WD_BATCH):
                batch = todo[i:i + WD_BATCH]
                if i:
                    time.sleep(WD_PAUSE)
                values = " ".join(v for s in batch for v in _site_values(s["site"]))
                try:
                    r = client.post(WD_SPARQL, data={"query": QUERY % values, "format": "json"})
                    if r.status_code in (429, 503):
                        log.warning("Wikidata asks to slow down: stop for now")
                        break
                    r.raise_for_status()
                except httpx.HTTPError as exc:
                    log.warning("Wikidata unavailable: %s", exc)
                    break
                self._absorb(batch, r.json()["results"]["bindings"])
                done += len(batch)
        finally:
            if own:
                client.close()
        _cache_write(self.cache, {"sources": self.data})
        return done

    def _absorb(self, batch: list[dict], rows: list[dict]) -> None:
        by_host: dict[str, list[dict]] = {}
        for b in rows:
            host = (urlparse(b["site"]["value"]).hostname or "").removeprefix("www.")
            by_host.setdefault(host, []).append(b)
        now = time.time()
        for s in batch:
            host = (urlparse(s["site"]).hostname or "").removeprefix("www.")
            hits = by_host.get(host, [])
            # several items can share a website: keep the one that has owners, named like the outlet if possible
            items: dict[str, dict] = {}
            for b in hits:
                q = b["item"]["value"].rsplit("/", 1)[-1]
                it = items.setdefault(q, {"item": q, "label": b.get("itemLabel", {}).get("value"), "owners": {},
                                          "parent": None})
                if "owner" in b:
                    oq = b["owner"]["value"].rsplit("/", 1)[-1]
                    o = it["owners"].setdefault(oq, {"qid": oq, "name": b.get("ownerLabel", {}).get("value", oq),
                                                     "types": set(), "net": None, "up": {}})
                    if "ownerType" in b:
                        o["types"].add(b["ownerType"]["value"].rsplit("/", 1)[-1])
                    if "net" in b:
                        try:
                            o["net"] = max(o["net"] or 0, float(b["net"]["value"]))
                        except ValueError:
                            pass
                    if "up" in b:
                        uq = b["up"]["value"].rsplit("/", 1)[-1]
                        u = o["up"].setdefault(uq, {"qid": uq, "name": b.get("upLabel", {}).get("value", uq),
                                                    "types": set(), "net": None})
                        if "upType" in b:
                            u["types"].add(b["upType"]["value"].rsplit("/", 1)[-1])
                        if "upNet" in b:
                            try:
                                u["net"] = max(u["net"] or 0, float(b["upNet"]["value"]))
                            except ValueError:
                                pass
                if "parent" in b and not it["parent"]:
                    it["parent"] = b.get("parentLabel", {}).get("value")
            best = sorted(items.values(), key=lambda it: (not it["owners"],
                                                          _compact(it["label"] or "") != _compact(s.get("name"))))
            entry = {"checked": now, "owners": []}
            if best:
                it = best[0]
                entry.update({"item": it["item"], "label": it["label"], "parent": it["parent"]})
                for o in it["owners"].values():
                    if o["name"] == o["qid"]:          # no label: an item nobody described
                        continue
                    ups = [u for u in o["up"].values() if u["name"] != u["qid"]]
                    entry["owners"].append({"name": o["name"], "qid": o["qid"], "kind": _kind(o["types"], o["net"], o["name"]),
                                            "up": [{"name": u["name"], "qid": u["qid"],
                                                    "kind": _kind(u["types"], u["net"], u["name"])} for u in ups[:3]]})
            self.data[s["id"]] = entry

    def owners(self, source: dict) -> dict | None:
        """The same shape as Ownership.owners(): chain, ultimate owners and credit."""
        d = self.get(source["id"])
        if not d:
            return None
        chain, ultimate = [], {}
        media = d.get("label") or source.get("name")
        n = len(d["owners"])
        for o in d["owners"]:
            chain.append({"owner": o["name"], "owned": media, "share": None, "kind": o["kind"]})
            if o["up"]:
                for u in o["up"]:
                    chain.append({"owner": u["name"], "owned": o["name"], "share": None, "kind": u["kind"]})
                    ultimate[u["name"]] = {"name": u["name"], "kind": u["kind"], "share": round(1 / n / len(o["up"]), 3)}
            else:
                ultimate[o["name"]] = {"name": o["name"], "kind": o["kind"], "share": round(1 / n, 3)}
        credit = dict(WD_CREDIT, url=f"https://www.wikidata.org/wiki/{d['item']}") if d.get("item") else WD_CREDIT
        return {"media": media, "chain": chain, "ultimate": sorted(ultimate.values(), key=lambda o: -o["share"]),
                "credit": credit, "from": "wikidata"}


# ------------------------------------------------------------------------------------------- further reading
EU = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU",
      "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"}
MOM = {"AL", "AR", "AM", "BA", "BR", "KH", "CO", "EG", "DE", "GH", "IN", "IE", "XK", "LB", "MX", "MD", "MN", "ME",
       "MA", "MK", "PK", "PE", "PH", "RS", "LK", "TZ", "TN", "TR", "UA"}


def further_reading(country: str | None) -> list[dict]:
    """Where to read more about who owns the media of a country."""
    cc = (country or "").upper()
    out = []
    if cc in EU:
        out.append({"key": "euromo", "url": "https://media-ownership.eu/"})
        out.append({"key": "mpm", "url": "https://cmpf.eui.eu/media-pluralism-monitor/"})
    if cc in MOM:
        out.append({"key": "mom", "url": "https://www.mom-gmr.org/"})
    out.append({"key": "smm", "url": "https://statemediamonitor.com"})
    return out
