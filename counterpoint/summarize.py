"""AI-free digest of a topic: extractive summary, shared facts, words specific to each camp."""
from __future__ import annotations

import math
from collections import Counter, defaultdict

from .text import fold, numbers, proper_nouns, split_sentences, stem, tokens, words


GENERIC_NAMES = {fold(w) for w in """Union Etat Etats Gouvernement Président Ministre Premier Parlement
    Assemblée Sénat Conseil Commission Europe""".split()}


def _sim(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / (math.log(len(a) + 1) + math.log(len(b) + 1))


def extractive_summary(articles: list[dict], max_sentences: int = 4) -> list[dict]:
    """TextRank over every sentence of the topic, then a diversity filter (MMR).

    Returns [{"text", "article_id", "source_id", "camp"}] in reading order of importance.
    """
    sents = []
    for a in articles:
        body = a.get("summary") or ""
        candidates = split_sentences(body) or ([body] if len(body) > 40 else [])
        if a.get("title") and not candidates:
            candidates = [a["title"].rstrip(".") + "."]
        for s in candidates[:6]:
            toks = set(tokens(s))
            if len(toks) >= 4:
                sents.append({"text": s, "toks": toks, "article_id": a["id"],
                              "source_id": a["source_id"], "camp": a.get("camp")})
    if not sents:
        return []
    n = len(sents)
    w = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if sents[i]["source_id"] == sents[j]["source_id"]:
                s = _sim(sents[i]["toks"], sents[j]["toks"]) * 0.3  # a source agreeing with itself counts less
            else:
                s = _sim(sents[i]["toks"], sents[j]["toks"])
            w[i][j] = w[j][i] = s
    out_sum = [sum(row) or 1.0 for row in w]
    score = [1.0] * n
    for _ in range(30):
        score = [0.15 + 0.85 * sum(w[j][i] / out_sum[j] * score[j] for j in range(n)) for i in range(n)]
    order = sorted(range(n), key=lambda i: -score[i])
    chosen: list[int] = []
    for i in order:
        if len(chosen) >= max_sentences:
            break
        if any(len(sents[i]["toks"] & sents[c]["toks"]) / len(sents[i]["toks"] | sents[c]["toks"]) > 0.35
               for c in chosen):
            continue
        chosen.append(i)
    return [{k: sents[i][k] for k in ("text", "article_id", "source_id", "camp")} for i in chosen]


def shared_facts(articles: list[dict], min_share: float = 0.5) -> dict:
    """Names and figures quoted by at least half of the sources (min 2)."""
    by_source_names: dict[str, set[str]] = defaultdict(set)
    by_source_nums: dict[str, set[str]] = defaultdict(set)
    surface: dict[str, Counter] = defaultdict(Counter)
    for a in articles:
        text = (a.get("title") or "") + ". " + (a.get("summary") or "")
        for noun in proper_nouns(text):
            key = fold(noun)
            if key in GENERIC_NAMES:
                continue
            by_source_names[a["source_id"]].add(key)
            surface[key][noun] += 1
        for num in numbers(text):
            num = num.strip()
            if len(num) >= 2:
                by_source_nums[a["source_id"]].add(num)
    n_sources = len({a["source_id"] for a in articles})
    need = max(2, math.ceil(n_sources * min_share))

    def common(by_source):
        c = Counter()
        for vals in by_source.values():
            c.update(vals)
        return [k for k, v in c.most_common() if v >= need]

    return {
        "names": [surface[k].most_common(1)[0][0] for k in common(by_source_names)][:10],
        "figures": common(by_source_nums)[:8],
    }


def camp_words(articles: list[dict], top: int = 8) -> dict:
    """Words used much more by one camp than the other (weighted log-odds with a prior)."""
    counts = {"mainstream": Counter(), "independent": Counter()}
    surface: dict[str, Counter] = defaultdict(Counter)
    for a in articles:
        camp = a.get("camp")
        if camp not in counts:
            continue
        text = (a.get("title") or "") + " " + (a.get("summary") or "")
        for raw in words(text):
            toks = tokens(raw)
            if not toks:
                continue
            counts[camp][toks[0]] += 1
            word = raw.lower().replace("’", "'")
            if "'" in word and len(word.split("'", 1)[0]) <= 2:
                word = word.split("'", 1)[1]
            surface[toks[0]][word] += 1
    if not counts["mainstream"] or not counts["independent"]:
        return {"mainstream": [], "independent": []}
    prior = counts["mainstream"] + counts["independent"]
    a0 = sum(prior.values())
    n1, n2 = sum(counts["mainstream"].values()), sum(counts["independent"].values())
    z = {}
    for t, p in prior.items():
        y1, y2 = counts["mainstream"][t], counts["independent"][t]
        if y1 + y2 < 2:
            continue
        l1 = math.log((y1 + p) / (n1 + a0 - y1 - p))
        l2 = math.log((y2 + p) / (n2 + a0 - y2 - p))
        var = 1 / (y1 + p) + 1 / (y2 + p)
        z[t] = (l1 - l2) / math.sqrt(var)
    ranked = sorted(z.items(), key=lambda kv: kv[1])
    name = lambda t: surface[t].most_common(1)[0][0]
    return {
        "mainstream": [name(t) for t, v in reversed(ranked) if v > 0.5][:top],
        "independent": [name(t) for t, v in ranked if v < -0.5][:top],
    }


def digest(articles: list[dict]) -> dict:
    return {
        "summary": extractive_summary(articles),
        "shared": shared_facts(articles),
        "camp_words": camp_words(articles),
    }
