"""Who owns which media outlet.

Data: "Médias français, qui possède quoi ?" by Le Monde diplomatique and Acrimed
(https://github.com/mdiplo/Medias_francais). The dataset is downloaded at runtime
and cached; it is not redistributed with the app.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import time
from pathlib import Path

import httpx

from .text import fold

log = logging.getLogger(__name__)

DATASET = "https://raw.githubusercontent.com/mdiplo/Medias_francais/master/"
FILES = ["medias.tsv", "personnes.tsv", "organisations.tsv", "personne-media.tsv",
         "personne-organisation.tsv", "organisation-organisation.tsv", "organisation-media.tsv"]
CREDIT = {"name": "Le Monde diplomatique & Acrimed — Médias français, qui possède quoi ?",
          "url": "https://github.com/mdiplo/Medias_francais"}

STATE_HINTS = ("republique", "province de", "qatar investment", "etat ")
NON_PROFIT_HINTS = ("fondation", "fonds de dotation", "fonds pour", "association", "les amis du",
                    "augustins", "societe des lecteurs")
COOPERATIVE_HINTS = ("credit mutuel", "credit agricole", "cooperative", "mutuelle")


def _read_tsv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text), delimiter="\t"))


def _pct(value: str) -> float | None:
    value = (value or "").replace("%", "").replace(",", ".").strip()
    try:
        return float(value)
    except ValueError:
        return None


class Ownership:
    def __init__(self, cache_dir: Path):
        self.cache = cache_dir / "ownership.json"
        self.parents: dict[str, list[tuple[str, float | None]]] = {}
        self.people: dict[str, dict] = {}
        self.media_names: dict[str, str] = {}
        self.updated = 0.0

    # -- loading -----------------------------------------------------------------
    def load(self, max_age_days: int = 30) -> None:
        raw = None
        if self.cache.exists():
            raw = json.loads(self.cache.read_text("utf-8"))
            if time.time() - raw.get("fetched", 0) > max_age_days * 86400:
                raw = self._download() or raw
        else:
            raw = self._download()
        if raw:
            self._index(raw)

    def _download(self) -> dict | None:
        try:
            with httpx.Client(timeout=20, follow_redirects=True) as client:
                tables = {f: client.get(DATASET + f).raise_for_status().text for f in FILES}
        except Exception as exc:  # network down: keep the cache
            log.warning("ownership dataset unavailable: %s", exc)
            return None
        raw = {"fetched": time.time(), "tables": tables}
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        self.cache.write_text(json.dumps(raw), "utf-8")
        return raw

    def _index(self, raw: dict) -> None:
        t = {name: _read_tsv(text) for name, text in raw["tables"].items()}
        self.updated = raw.get("fetched", 0)
        for row in t["medias.tsv"]:
            self.media_names[fold(row["Nom"])] = row["Nom"]
        for row in t["personnes.tsv"]:
            forbes = next((row[k] for k in sorted(row) if k and k.startswith("milliardaireForbes") and row[k]), "")
            challenges = next((row[k] for k in sorted(row, reverse=True)
                               if k and k.startswith("rangChallenges") and row[k]), "")
            self.people[row["Nom"]] = {"billionaire": bool(forbes or (challenges and int(challenges) <= 100)),
                                       "rich_list": bool(challenges)}
        for name in ("personne-media.tsv", "personne-organisation.tsv",
                     "organisation-organisation.tsv", "organisation-media.tsv"):
            for row in t[name]:
                self.parents.setdefault(row["cible"], []).append((row["origine"], _pct(row.get("valeur", ""))))

    # -- queries -----------------------------------------------------------------
    def kind(self, name: str) -> str:
        if name in self.people:
            return "billionaire" if self.people[name]["billionaire"] else "person"
        f = fold(name)
        if any(h in f for h in STATE_HINTS):
            return "state"
        if any(h in f for h in NON_PROFIT_HINTS):
            return "non_profit"
        if any(h in f for h in COOPERATIVE_HINTS):
            return "cooperative"
        return "company"

    def owners(self, media: str) -> dict | None:
        """Ultimate owners of a media (walks up the shareholder chain)."""
        name = self.media_names.get(fold(media), media)
        if name not in self.parents:
            return None
        chain, seen = [], set()
        ultimate: dict[str, float] = {}

        def walk(node: str, depth: int, weight: float) -> None:
            parents = self.parents.get(node, [])
            # "contrôle" without a figure counts as a majority stake
            stakes = [(p, s if s is not None else 51.0) for p, s in parents]
            top = max((s for _, s in stakes), default=0)
            for parent, share in stakes:
                if parent in seen or depth > 6:
                    continue
                seen.add(parent)
                # the largest shareholder holding 25 % or more controls the company
                part = 1.0 if share >= 25 and share == top else share / 100
                share = None if share == 51.0 and (parent, None) in parents else share
                chain.append({"owner": parent, "owned": node, "share": share, "kind": self.kind(parent)})
                if parent in self.parents:
                    walk(parent, depth + 1, weight * part)
                else:
                    ultimate[parent] = ultimate.get(parent, 0) + weight * part

        walk(name, 0, 1.0)
        owners = [{"name": n, "kind": self.kind(n), "share": round(min(w, 1.0), 3)}
                  for n, w in sorted(ultimate.items(), key=lambda kv: -kv[1])]
        return {"media": name, "chain": chain, "ultimate": owners, "credit": CREDIT}
