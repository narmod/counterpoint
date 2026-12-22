"""Group articles that talk about the same story.

Method: TF-IDF vectors (title counted twice, proper nouns boosted) compared with
cosine similarity, then a single-pass clustering on a sliding 48 h window.
No external service. An inverted index limits comparisons to topics that share words.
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
    # Norms of centroid and words, computed once and reset when the topic grows.
    _cn: float = 0.0
    _wn: float = 0.0

    def cnorm(self) -> float:
        if not self._cn:
            self._cn = _norm(self.centroid)
        return self._cn

    def wnorm(self) -> float:
        if not self._wn:
            self._wn = _norm(self.words)
        return self._wn

    def absorb(self, centroid: Counter, words: Counter, sources: set[str], ids: list[int],
               first_ts: float, last_ts: float) -> None:
        self.article_ids += ids
        self.centroid.update(centroid)
        self.words.update(words)
        self.sources |= sources
        self.first_ts = min(self.first_ts, first_ts)
        self.last_ts = max(self.last_ts, last_ts)
        self._cn = self._wn = 0.0


def _norm(v: Counter) -> float:
    return math.sqrt(sum(x * x for x in v.values())) or 1.0


def _dot(a: Counter, b: Counter) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(t, 0.0) for t, v in a.items())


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
    return _dot(a, b) / (_norm(a) * _norm(b))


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
    # Inverted index: word -> topics that use it. A topic sharing no word with the article has an
    # event similarity of 0, so only these candidates need a comparison (the slow part before 0.20.1
    # was comparing every article with every topic).
    index: dict[str, list[int]] = {}
    use_index = event_threshold > 0
    for art in sorted(articles, key=lambda a: a["published"]):
        vec, words = _vectors(art, idf, frequent)
        if not vec:
            continue
        if use_index:
            # Accumulate the event dot products of all candidate topics in one sweep of the index.
            acc: dict[int, float] = {}
            for term, v in words.items():
                for j in index.get(term, ()):
                    acc[j] = acc.get(j, 0.0) + v * topics[j].words[term]
            cand = acc.items()
        else:
            cand = ((j, _dot(words, t.words)) for j, t in enumerate(topics))
        best, best_sim = None, 0.0
        for j, wdot in cand:
            t = topics[j]
            if art["published"] - t.last_ts > WINDOW_HOURS * 3600:
                continue
            if wdot / t.wnorm() < event_threshold:   # article vectors have norm 1
                continue
            sim = _dot(vec, t.centroid) / t.cnorm()
            if sim > best_sim:
                best, best_sim = j, sim
        if best is not None and best_sim >= threshold:
            t = topics[best]
            new_terms = [w for w in words if w not in t.words]
            t.absorb(vec, words, {art["source_id"]}, [art["id"]], art["published"], art["published"])
            for w in new_terms:
                index.setdefault(w, []).append(best)
        else:
            topics.append(Topic([art["id"]], Counter(vec), Counter(words), {art["source_id"]},
                                art["published"], art["published"]))
            for w in words:
                index.setdefault(w, []).append(len(topics) - 1)
    return _merge(topics, threshold, event_threshold)


def _merge(topics: list[Topic], threshold: float, event_threshold: float) -> list[Topic]:
    """Second pass: a single pass depends on arrival order, so merge topics that ended up close.

    Each round goes once through the topics, smallest first, and merges each one into its closest
    larger topic. Rounds repeat until nothing moves (usually two or three), instead of starting
    over after every single merge."""
    while True:
        topics.sort(key=lambda t: len(t.article_ids))
        index: dict[str, set[int]] = {}
        if event_threshold > 0:
            for j, t in enumerate(topics):
                for w in t.words:
                    index.setdefault(w, set()).add(j)
        alive = [True] * len(topics)
        merged = False
        for i, small in enumerate(topics):
            if event_threshold > 0:
                acc: dict[int, float] = {}
                for w, v in small.words.items():
                    for j in index.get(w, ()):
                        if j > i:
                            acc[j] = acc.get(j, 0.0) + v * topics[j].words[w]
                cand = acc.items()
            else:
                cand = ((j, _dot(small.words, topics[j].words)) for j in range(i + 1, len(topics)))
            best, best_sim = None, 0.0
            for j, wdot in cand:
                if not alive[j]:
                    continue
                big = topics[j]
                if abs(big.first_ts - small.first_ts) > WINDOW_HOURS * 3600:
                    continue
                if wdot / (small.wnorm() * big.wnorm()) < event_threshold:
                    continue
                sim = _dot(small.centroid, big.centroid) / (small.cnorm() * big.cnorm())
                if sim > best_sim or (sim == best_sim and best is not None and j < best):
                    best, best_sim = j, sim
            if best is not None and best_sim >= threshold:
                big = topics[best]
                big.absorb(small.centroid, small.words, small.sources, small.article_ids,
                           small.first_ts, small.last_ts)
                if event_threshold > 0:
                    for w in small.words:
                        index.setdefault(w, set()).add(best)
                alive[i] = False
                merged = True
        topics = [t for k, t in enumerate(topics) if alive[k]]
        if not merged:
            return topics


def top_terms(topic: Topic, n: int = 6) -> list[str]:
    return [t for t, _ in topic.centroid.most_common(n)]
