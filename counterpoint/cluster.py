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
# Two stories about the same well-known person (a candidate's rally and the same candidate's gaffe)
# share the name but not the words that say what happened. So an article joins a topic only if it is
# also similar once the names that recur all over the news are left out.
EVENT_THRESHOLD = 0.15
FREQUENT_NAME_SHARE = 0.01   # a name in more than 1 % of the articles (and at least 5) is "frequent"
WINDOW_HOURS = 48


@dataclass
class Topic:
    article_ids: list[int] = field(default_factory=list)
    centroid: Counter = field(default_factory=Counter)
    words: Counter = field(default_factory=Counter)
    sources: set[str] = field(default_factory=set)
    first_ts: float = 0.0
    last_ts: float = 0.0


def _normalise(tf: Counter, idf: dict[str, float]) -> Counter:
    vec = Counter({t: c * idf.get(t, 1.0) for t, c in tf.items()})
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return Counter({t: v / norm for t, v in vec.items()})


def _vectors(article: dict, idf: dict[str, float], frequent: set[str]) -> tuple[Counter, Counter]:
    """(full vector, event vector). The second one leaves out frequent names, so it says what happened."""
    title = article.get("title") or ""
    body = article.get("summary") or ""
    tf = Counter(tokens(title) * 2 + tokens(body))
    names = set()
    for noun in proper_nouns(title + ". " + body):
        key = stem(fold(noun))
        names.add(key)
        tf[key] += 1.5
    words = Counter({t: c for t, c in tf.items() if not (t in names and t in frequent)})
    return _normalise(tf, idf), _normalise(words, idf)


def _cosine(a: Counter, b: Counter) -> float:
    if len(a) > len(b):
        a, b = b, a
    dot = sum(v * b.get(t, 0.0) for t, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values())) or 1.0
    nb = math.sqrt(sum(v * v for v in b.values())) or 1.0
    return dot / (na * nb)


def _doc_freq(articles: list[dict]) -> Counter:
    df: Counter = Counter()
    for a in articles:
        df.update(set(tokens((a.get("title") or "") + " " + (a.get("summary") or ""))))
    return df


def build_idf(articles: list[dict], df: Counter | None = None) -> dict[str, float]:
    df = df if df is not None else _doc_freq(articles)
    n = len(articles) or 1
    return {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}


def frequent_names(articles: list[dict], df: Counter) -> set[str]:
    limit = max(5, FREQUENT_NAME_SHARE * len(articles))
    out = set()
    for a in articles:
        for noun in proper_nouns((a.get("title") or "") + ". " + (a.get("summary") or "")):
            key = stem(fold(noun))
            if df.get(key, 0) >= limit:
                out.add(key)
    return out


def cluster(articles: list[dict], threshold: float = THRESHOLD,
            event_threshold: float = EVENT_THRESHOLD) -> list[Topic]:
    """articles: dicts with id, title, summary, source_id, published (unix ts)."""
    df = _doc_freq(articles)
    idf = build_idf(articles, df)
    frequent = frequent_names(articles, df)
    topics: list[Topic] = []
    for art in sorted(articles, key=lambda a: a["published"]):
        vec, words = _vectors(art, idf, frequent)
        if not vec:
            continue
        best, best_sim = None, 0.0
        for t in topics:
            if art["published"] - t.last_ts > WINDOW_HOURS * 3600:
                continue
            if _cosine(words, t.words) < event_threshold:
                continue
            sim = _cosine(vec, t.centroid)
            if sim > best_sim:
                best, best_sim = t, sim
        if best is not None and best_sim >= threshold:
            best.article_ids.append(art["id"])
            best.centroid.update(vec)
            best.words.update(words)
            best.sources.add(art["source_id"])
            best.last_ts = max(best.last_ts, art["published"])
        else:
            topics.append(Topic([art["id"]], Counter(vec), Counter(words), {art["source_id"]},
                                art["published"], art["published"]))
    return _merge(topics, threshold, event_threshold)


def _merge(topics: list[Topic], threshold: float, event_threshold: float) -> list[Topic]:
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
                if _cosine(small.words, big.words) < event_threshold:
                    continue
                sim = _cosine(small.centroid, big.centroid)
                if sim > best_sim:
                    best, best_sim = big, sim
            if best is not None and best_sim >= threshold:
                best.article_ids += small.article_ids
                best.centroid.update(small.centroid)
                best.words.update(small.words)
                best.sources |= small.sources
                best.first_ts = min(best.first_ts, small.first_ts)
                best.last_ts = max(best.last_ts, small.last_ts)
                topics.pop(i)
                changed = True
                break
    return topics


def top_terms(topic: Topic, n: int = 6) -> list[str]:
    return [t for t, _ in topic.centroid.most_common(n)]
