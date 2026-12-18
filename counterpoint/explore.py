"""Explore: trends, names in the news, words of each camp, dates to come, and the reader's own news diet.
All computed from the articles collected, without AI."""
from __future__ import annotations

import json
import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from . import users
from .summarize import camp_words
from .text import ALL_STOPWORDS, clean_html, fold, split_sentences

# ---------------------------------------------------------------------------------- names
_CAP = r"[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’\-]+(?:-[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+)?"
_PARTICLE = r"(?:de|du|des|d'|von|van|der|da|di|al|ben|bin|el|la|le)"
NAME_RE = re.compile(rf"\b({_CAP}(?:\s+(?:{_PARTICLE}\s+){{0,2}}{_CAP}){{1,2}})\b")
NOT_NAMES = {fold(w) for w in """Le La Les Un Une Des Ce Cette Ces Mais Pour Dans Sur Avec Selon Après Avant Depuis Comme
    Quand Lundi Mardi Mercredi Jeudi Vendredi Samedi Dimanche Janvier Février Mars Avril Mai Juin Juillet Août
    Septembre Octobre Novembre Décembre The This That These With From After Before Monday Tuesday Wednesday Thursday
    Friday Saturday Sunday January February March April May June July August September October November December
    Nouvel Nouvelle Premier Première Président Présidente Ministre Monsieur Madame Mr Mrs""".split()}


def names_in(text: str) -> list[str]:
    """Names of two or three capitalised words ("Emmanuel Macron", "Banque centrale" is not one): people, places,
    organisations. A sentence's first word counts only when the name goes on after it."""
    out = []
    for m in NAME_RE.finditer(text or ""):
        parts = re.sub(r"\s+", " ", m.group(1).replace("’", "'")).strip(" -'").split()
        while parts and fold(parts[0]) in NOT_NAMES:
            parts = parts[1:]
        if len(parts) < 2 or any(fold(p) in NOT_NAMES for p in parts):
            continue
        out.append(" ".join(parts))
    return out


# ---------------------------------------------------------------------------------- dates to come
MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
          "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12, "january": 1, "february": 2, "march": 3,
          "april": 4, "may": 5, "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
          "november": 11, "december": 12}
_FR_DATE = re.compile(r"\b(?:(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\s+)?(1er|[0-3]?\d)\s+"
                      r"(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|"
                      r"d[ée]cembre)(?:\s+(20\d\d))?\b(?!\s+[12]\d\d\d)", re.I)
_EN_DATE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)"
                      r"\s+([0-3]?\d)(?:st|nd|rd|th)?(?:,?\s+(20\d\d))?\b(?!,?\s+[12]\d\d\d)")
KINDS = {
    "vote": r"vot|scrutin|[ée]lection|r[ée]f[ée]rendum|primaire|budget|loi |motion|49[.,]3|ballot|election",
    "justice": r"proc[eè]s|audience|jugement|verdict|d[ée]lib[ée]r|cour |tribunal|trial|hearing|ruling",
    "meeting": r"sommet|r[ée]uni|conseil|conf[ée]rence|rencontre|visite|summit|meeting|talks|cop\d",
    "strike": r"gr[eè]ve|manifest|mobilis|rassemblement|blocage|strike|protest|march",
    "release": r"sortie|lancement|ouverture|inaugur|publication|annonce|launch|release|opens",
    "deadline": r"[ée]ch[ée]ance|date limite|entr[ée]e? en vigueur|deadline|takes effect|expire",
}


def dates_in(text: str, published: float, horizon_days: int = 180) -> list[tuple[date, str]]:
    """Dates to come quoted in a text, with the sentence around them. Without a year, the next such date after
    publication."""
    pub = datetime.fromtimestamp(published).date()
    today = date.today()
    out = []
    for sentence in split_sentences(text) or [text]:
        found = []
        for m in _FR_DATE.finditer(sentence):
            d, mo, y = m.group(1), fold(m.group(2)), m.group(3)
            found.append((1 if d.lower() == "1er" else int(d), MONTHS[mo], y))
        for m in _EN_DATE.finditer(sentence):
            found.append((int(m.group(2)), MONTHS[m.group(1).lower()], m.group(3)))
        for d, mo, y in found:
            try:
                when = date(int(y), mo, d) if y else date(pub.year, mo, d)
                if not y and when < pub - timedelta(days=1):
                    when = date(pub.year + 1, mo, d)
            except ValueError:
                continue
            if today <= when <= today + timedelta(days=horizon_days):
                out.append((when, sentence.strip()))
    return out


def kind_of(sentence: str) -> str | None:
    s = sentence.lower()
    for k, rx in KINDS.items():
        if re.search(rx, s):
            return k
    return None


class Explore:
    def __init__(self, engine):
        self.engine = engine
        self.db = engine.db
        self.db.execute("CREATE TABLE IF NOT EXISTS reads (id INTEGER PRIMARY KEY, article_id INTEGER, source_id TEXT, "
                        "themes TEXT, ts REAL, how TEXT)")
        self.db.execute("CREATE INDEX IF NOT EXISTS ix_reads_ts ON reads(ts)")
        users.ensure_owner(self.db, "reads")

    def _arts(self, since: float, fields="id, source_id, title, summary, published, topic_id, themes"):
        return self.db.query(f"SELECT {fields} FROM articles WHERE published >= ?", (since,))

    # -- trends --------------------------------------------------------------------------------
    def trends(self, hours: int = 24) -> dict:
        now = time.time()
        topics = {t["id"]: t for t in self.db.query("SELECT id, title, source_count, themes FROM topics")}
        series: dict[int, list[int]] = defaultdict(lambda: [0] * hours)
        for a in self._arts(now - hours * 3600, "published, topic_id"):
            if a["topic_id"] in topics:
                h = min(hours - 1, int((now - a["published"]) // 3600))
                series[a["topic_id"]][hours - 1 - h] += 1
        rows = []
        for tid, s in series.items():
            recent, before = sum(s[-3:]), sum(s[-12:-3])
            rate_now, rate_before = recent / 3, before / 9
            total = sum(s)
            if total < 3:
                continue
            momentum = (rate_now - rate_before) / (rate_before + 0.5)
            t = topics[tid]
            rows.append({"id": tid, "title": t["title"], "sources": t["source_count"], "spark": s, "total": total,
                         "last3h": recent, "momentum": round(momentum, 2),
                         "themes": json.loads(t["themes"] or "[]")})
        rising = sorted([r for r in rows if r["momentum"] > 0.3 and r["last3h"] >= 2], key=lambda r: -r["momentum"])
        falling = sorted([r for r in rows if r["momentum"] < -0.5], key=lambda r: r["momentum"])
        hot = sorted(rows, key=lambda r: -r["total"])
        return {"hours": hours, "rising": rising[:12], "falling": falling[:12], "busiest": hot[:12]}

    # -- names ---------------------------------------------------------------------------------
    def names(self, hours: int = 48, limit: int = 40) -> list[dict]:
        smap = self.engine.source_map()
        outlets: dict[str, dict[str, set]] = defaultdict(lambda: {"mainstream": set(), "independent": set()})
        surface: dict[str, Counter] = defaultdict(Counter)
        for a in self._arts(time.time() - hours * 3600):
            camp = smap.get(a["source_id"], {}).get("camp") or "mainstream"
            for n in set(names_in((a["title"] or "") + ". " + clean_html(a["summary"] or ""))):
                k = fold(n)
                outlets[k].setdefault(camp, set()).add(a["source_id"])
                surface[k][n] += 1
        rows = []
        for k, o in outlets.items():
            m, i = len(o.get("mainstream", ())), len(o.get("independent", ()))
            if m + i >= 2:
                rows.append({"name": surface[k].most_common(1)[0][0], "outlets": m + i, "mainstream": m,
                             "independent": i})
        rows.sort(key=lambda r: -r["outlets"])
        return rows[:limit]

    def person(self, name: str) -> dict:
        """Who talks about this name, how often (archives), and with which words on each side."""
        name = re.sub(r"[\"*()]", " ", name).strip()
        key = name
        found = self.engine.archive.search(f'"{name}"', limit=60)
        last = name.split()[-1] if " " in name else ""
        if found.get("total", 0) < 5 and len(last) >= 5:
            # Headlines often give only the surname ("Zelensky"): fall back to it when the full name is rare.
            alt = self.engine.archive.search(f'"{last}"', limit=60)
            if alt.get("total", 0) > found.get("total", 0):
                found, key = alt, last
        smap = self.engine.source_map()
        arts = []
        for r in self.db.query("SELECT a.source_id, a.title, a.summary FROM archive a WHERE a.title LIKE ? "
                               "OR a.summary LIKE ? ORDER BY published DESC LIMIT 3000", (f"%{key}%", f"%{key}%")):
            arts.append({**r, "camp": smap.get(r["source_id"], {}).get("camp")})
        words = camp_words(arts, top=12) if arts else {"mainstream": [], "independent": []}
        k = fold(name)
        words = {c: [w for w in ws if fold(w) not in k.split()] for c, ws in words.items()}
        k = fold(key)
        topics = [t for t in self.engine.topics(limit=100000) if k in fold(t["title"] or "")][:8]
        co = Counter()
        for a in arts[:800]:
            for n in set(names_in((a["title"] or "") + ". " + (a["summary"] or ""))):
                if fold(n) != k and k not in fold(n):
                    co[n] += 1
        return {"name": name, **found, "words": words,
                "topics": [{"id": t["id"], "title": t["title"], "sources": t["source_count"]} for t in topics],
                "with": [n for n, c in co.most_common(10) if c >= 2]}

    # -- words of each camp --------------------------------------------------------------------
    def words(self, days: int = 7) -> dict:
        smap = self.engine.source_map()
        arts = [{**a, "camp": smap.get(a["source_id"], {}).get("camp")}
                for a in self._arts(time.time() - days * 86400, "source_id, title, summary")]
        overall = camp_words(arts, top=30)
        pairs = []
        for t in self.engine.topics(limit=40):
            cw = (t.get("digest") or {}).get("camp_words") or {}
            if cw.get("mainstream") and cw.get("independent") and t["mainstream_count"] and t["independent_count"]:
                pairs.append({"id": t["id"], "title": t["title"], "mainstream": cw["mainstream"][:6],
                              "independent": cw["independent"][:6]})
        counts = Counter(a["camp"] for a in arts)
        return {"days": days, "overall": overall, "topics": pairs[:15],
                "articles": {"mainstream": counts.get("mainstream", 0), "independent": counts.get("independent", 0)}}

    # -- dates to come ---------------------------------------------------------------------------
    def agenda(self, days: int = 120) -> list[dict]:
        smap = self.engine.source_map()
        topics = {t["id"]: t["title"] for t in self.db.query("SELECT id, title FROM topics")}
        by_key: dict[tuple, dict] = {}
        for a in self._arts(time.time() - 7 * 86400):
            text = (a["title"] or "") + ". " + clean_html(a["summary"] or "")
            for when, sentence in dates_in(text, a["published"], days):
                key = (when, a["topic_id"] or fold(sentence)[:60])
                e = by_key.setdefault(key, {"date": when.isoformat(), "sentence": sentence[:300],
                                            "kind": kind_of(sentence) or kind_of(a["title"] or ""), "topic_id": a["topic_id"],
                                            "topic": topics.get(a["topic_id"]), "outlets": set(),
                                            "article_id": a["id"], "title": a["title"]})
                e["outlets"].add(smap.get(a["source_id"], {}).get("name") or a["source_id"])
        out = []
        for e in by_key.values():
            e["outlets"] = sorted(e["outlets"])
            out.append(e)
        out.sort(key=lambda e: (e["date"], -len(e["outlets"])))
        return out

    # -- the reader's own diet -----------------------------------------------------------------------
    def record_read(self, article_id: int, how: str = "open") -> bool:
        rows = self.db.query("SELECT source_id, themes FROM articles WHERE id=?", (article_id,))
        if not rows:
            return False
        me = users.uid()
        recent = self.db.query("SELECT id FROM reads WHERE article_id=? AND ts > ? AND owner=?",
                               (article_id, time.time() - 3600, me))
        if not recent:
            self.db.execute("INSERT INTO reads(article_id, source_id, themes, ts, how, owner) VALUES(?,?,?,?,?,?)",
                            (article_id, rows[0]["source_id"], rows[0]["themes"], time.time(), how[:10], me))
        return True

    def clear_reads(self) -> None:
        self.db.execute("DELETE FROM reads WHERE owner=?", (users.uid(),))

    def diet(self, days: int = 30) -> dict:
        smap = self.engine.source_map()
        reads = self.db.query("SELECT * FROM reads WHERE ts >= ? AND owner=?", (time.time() - days * 86400, users.uid()))
        camps, outlets, themes, scores = Counter(), Counter(), Counter(), []
        for r in reads:
            s = smap.get(r["source_id"], {})
            camps[s.get("camp") or "mainstream"] += 1
            outlets[s.get("name") or r["source_id"]] += 1
            themes.update(json.loads(r["themes"] or "[]"))
            sc = (s.get("independence") or {}).get("score")
            if sc is not None:
                scores.append(sc)
        n = len(reads)
        main_share = camps.get("mainstream", 0) / n if n else 0
        bubble = None
        if n >= 10 and main_share >= 0.8:
            bubble = "mainstream"
        elif n >= 10 and main_share <= 0.2:
            bubble = "independent"
        suggest = []
        if bubble:
            other = "independent" if bubble == "mainstream" else "mainstream"
            suggest = self.engine.blindspots().get(other, [])[:4]
        top_outlet_share = outlets.most_common(1)[0][1] / n if n else 0
        per_day = Counter(time.strftime("%Y-%m-%d", time.localtime(r["ts"])) for r in reads)
        return {"days": days, "reads": n, "camps": dict(camps), "mainstream_share": round(main_share, 3),
                "outlets": outlets.most_common(12), "distinct_outlets": len(outlets),
                "themes": themes.most_common(), "avg_independence": round(sum(scores) / len(scores)) if scores else None,
                "bubble": bubble, "top_outlet_share": round(top_outlet_share, 3), "suggest": suggest,
                "per_day": sorted(per_day.items())}
