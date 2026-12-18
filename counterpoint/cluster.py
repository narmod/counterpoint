"""Group articles that talk about the same story.

Method: TF-IDF vectors (title counted twice, proper nouns boosted) compared with
cosine similarity, then a single-pass clustering on a sliding 48 h window.
No external service, a few milliseconds for a thousand articles.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from .text import fold, proper_nouns, stem, tokens

THRESHOLD = 0.30
WINDOW_HOURS = 48


@dataclass
class Topic:
    article_ids: list[int] = field(default_factory=list)
    centroid: Counter = field(default_factory=Counter)
    sources: set[str] = field(default_factory=set)
    first_ts: float = 0.0
    last_ts: float = 0.0


def _vector(article: dict, idf: dict[str, float]) -> Counter:
    title = article.get("title") or ""
    body = article.get("summary") or ""
    tf = Counter(tokens(title) * 2 + tokens(body))
    for noun in proper_nouns(title + ". " + body):
        tf[stem(fold(noun))] += 1.5
    vec = Counter({t: c * idf.get(t, 1.0) for t, c in tf.items()})
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return Counter({t: v / norm for t, v in vec.items()})


def _cosine(a: Counter, b: Counter) -> float:
    if len(a) > len(b):
        a, b = b, a
    dot = sum(v * b.get(t, 0.0) for t, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values())) or 1.0
    nb = math.sqrt(sum(v * v for v in b.values())) or 1.0
    return dot / (na * nb)


def build_idf(articles: list[dict]) -> dict[str, float]:
    df: Counter = Counter()
    for a in articles:
        df.update(set(tokens((a.get("title") or "") + " " + (a.get("summary") or ""))))
    n = len(articles) or 1
    return {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}


def cluster(articles: list[dict], threshold: float = THRESHOLD) -> list[Topic]:
    """articles: dicts with id, title, summary, source_id, published (unix ts)."""
    idf = build_idf(articles)
    topics: list[Topic] = []
    for art in sorted(articles, key=lambda a: a["published"]):
        vec = _vector(art, idf)
        if not vec:
            continue
        best, best_sim = None, 0.0
        for t in topics:
            if art["published"] - t.last_ts > WINDOW_HOURS * 3600:
                continue
            sim = _cosine(vec, t.centroid)
            if sim > best_sim:
                best, best_sim = t, sim
        if best is not None and best_sim >= threshold:
            best.article_ids.append(art["id"])
            best.centroid.update(vec)
            best.sources.add(art["source_id"])
            best.last_ts = max(best.last_ts, art["published"])
        else:
            topics.append(Topic([art["id"]], Counter(vec), {art["source_id"]}, art["published"], art["published"]))
    return _merge(topics, threshold)


def _merge(topics: list[Topic], threshold: float) -> list[Topic]:
    """Second pass: a single pass depends on arrival order, so merge topics that ended up close."""
    changed = True
    while changed:
        changed = False
        topics.sort(key=lambda t: len(t.article_ids))
        for i, small in enumerate(topics):
            best, best_sim = None, 0.0
            for big in topics[i + 1:]:
                if abs(big.first_ts - small.first_ts) > WINDOW_HOURS * 3600:
                    continue
                sim = _cosine(small.centroid, big.centroid)
                if sim > best_sim:
                    best, best_sim = big, sim
            if best is not None and best_sim >= threshold:
                best.article_ids += small.article_ids
                best.centroid.update(small.centroid)
                best.sources |= small.sources
                best.first_ts = min(best.first_ts, small.first_ts)
                best.last_ts = max(best.last_ts, small.last_ts)
                topics.pop(i)
                changed = True
                break
    return topics


def top_terms(topic: Topic, n: int = 6) -> list[str]:
    return [t for t, _ in topic.centroid.most_common(n)]
