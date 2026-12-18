"""Place articles on the map using the official list of French communes.

Data: geo.api.gouv.fr (Etalab, open licence), cached locally.
Only articles from local and regional sources are geocoded: a national article
saying "Vienne" most likely means the Austrian capital, a local one the town in Isère.
"""
from __future__ import annotations

import json
import logging
import math
import re
import time
from pathlib import Path

import httpx

from .text import fold

log = logging.getLogger(__name__)
API = "https://geo.api.gouv.fr"
_CAP_SEQ = re.compile(r"\b[A-ZÀ-ÖØ-Þ][\wÀ-ÿ'’]*(?:[- ](?:[a-zà-ÿ]{1,3}[- ])?[A-ZÀ-ÖØ-Þ][\wÀ-ÿ'’]*)*")


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class Gazetteer:
    def __init__(self, cache_dir: Path):
        self.cache = cache_dir / "communes.json"
        self.by_name: dict[str, list[dict]] = {}
        self.departments: dict[str, dict] = {}
        self.regions: dict[str, str] = {}

    def load(self) -> None:
        data = None
        if self.cache.exists():
            data = json.loads(self.cache.read_text("utf-8"))
            if time.time() - data.get("fetched", 0) > 180 * 86400:
                data = self._download() or data
        else:
            data = self._download()
        if not data:
            return
        self.regions = {r["code"]: r["nom"] for r in data["regions"]}
        self.departments = {d["code"]: d for d in data["departements"]}
        for c in data["communes"]:
            if not c.get("centre"):
                continue
            lon, lat = c["centre"]["coordinates"]
            item = {"name": c["nom"], "insee": c["code"], "dept": c.get("codeDepartement"),
                    "region": c.get("codeRegion"), "pop": c.get("population") or 0, "lat": lat, "lon": lon}
            self.by_name.setdefault(fold(c["nom"]), []).append(item)

    def _download(self) -> dict | None:
        try:
            with httpx.Client(timeout=60) as client:
                communes = client.get(f"{API}/communes", params={
                    "fields": "nom,code,centre,codeDepartement,codeRegion,population", "format": "json"}).json()
                depts = client.get(f"{API}/departements").json()
                regions = client.get(f"{API}/regions").json()
        except Exception as exc:
            log.warning("communes list unavailable: %s", exc)
            return None
        data = {"fetched": time.time(), "communes": communes, "departements": depts, "regions": regions}
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        self.cache.write_text(json.dumps(data), "utf-8")
        return data

    def find_commune(self, name: str) -> dict | None:
        hits = self.by_name.get(fold(name))
        return max(hits, key=lambda c: c["pop"]) if hits else None

    def locate(self, text: str, home: dict, prefer_region: str | None = None) -> dict | None:
        """Best commune quoted in a text, preferring ones close to home or in the source's region."""
        best, best_rank = None, -1e9
        for m in _CAP_SEQ.finditer(text):
            phrase = m.group(0).replace("’", "'")
            candidates = [phrase]
            parts = re.split(r"[ ]", phrase)
            if len(parts) > 1:
                candidates += parts
            for cand in candidates:
                if len(cand) < 4:
                    continue
                for c in self.by_name.get(fold(cand), []):
                    d = distance_km(home["lat"], home["lon"], c["lat"], c["lon"])
                    if c["pop"] < 300 and d > 60:
                        continue  # tiny far-away homonyms are almost always false positives
                    rank = -d + math.log10(c["pop"] + 10) * 8 + len(cand)
                    if prefer_region and c["region"] == prefer_region:
                        rank += 150
                    if rank > best_rank:
                        best, best_rank = c, rank
        return best

    def region_name(self, code: str | None) -> str | None:
        return self.regions.get(code or "")

    def department_name(self, code: str | None) -> str | None:
        d = self.departments.get(code or "")
        return d["nom"] if d else None
