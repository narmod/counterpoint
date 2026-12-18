"""Small text utilities shared by clustering, summarising and classification.

Everything here is pure Python so the app runs on modest hardware
(a Raspberry Pi or a Home Assistant box) without any AI model.
"""
from __future__ import annotations

import html
import re
import unicodedata

STOPWORDS = {
    "fr": set("""
a à afin ai aie aient ainsi alors après as au aucun aujourd aujourdhui auprès aussi autre autres aux avant avec avoir
avait avaient bien c ça car ce ceci cela celle celles celui cependant certains ces cet cette ceux chaque chez ci comme
comment contre d dans de depuis des deux dit doit donc dont du elle elles en encore entre est et été être eu eux
fait faire fois font hors il ils j je jusqu l la le les leur leurs lors lui m ma mais me même mêmes moins mon n ne
ni non nos notre nous on ont ou où par parce pas pendant peu peut plus plusieurs pour pourquoi qu quand que quel
quelle quelles quels qui quoi s sa sans se selon ses si sien son sont sous sur t ta tandis te tes toi ton tous tout
toute toutes très trop tu un une unes uns vers via voici voilà vos votre vous y ans an selon après hier demain
cet ceux celle lundi mardi mercredi jeudi vendredi samedi dimanche janvier février mars avril mai juin juillet août
septembre octobre novembre décembre premier première nouveau nouvelle nouveaux nouvelles grand grande selon déjà
va vont faut ainsi lors entre tout tous être avoir sera seront serait était étaient ont avait faire fait
""".split()),
    "en": set("""
a about above after again against all am an and any are as at be because been before being below between both but
by can could did do does doing down during each few for from further had has have having he her here hers herself
him himself his how i if in into is it its itself just me more most my myself no nor not now of off on once only
or other our ours ourselves out over own same she should so some such than that the their theirs them themselves
then there these they this those through to too under until up very was we were what when where which while who
whom why will with would you your yours yourself yourselves says said new also after year years monday tuesday
wednesday thursday friday saturday sunday january february march april may june july august september october
november december first last one two three us via amid
""".split()),
}
ALL_STOPWORDS = STOPWORDS["fr"] | STOPWORDS["en"]

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿŒœ]+(?:[-'’][0-9A-Za-zÀ-ÖØ-öø-ÿŒœ]+)*")
_SENT_RE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÀ-ÖØ-Þ«\"“])")


def clean_html(raw: str | None) -> str:
    """Strip tags and entities, collapse whitespace."""
    if not raw:
        return ""
    text = _TAG_RE.sub(" ", raw)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


def fold(word: str) -> str:
    """Lower-case and remove accents ("Évêque" -> "eveque")."""
    word = unicodedata.normalize("NFKD", word.lower())
    return "".join(c for c in word if not unicodedata.combining(c))


def stem(word: str) -> str:
    """Very light stemmer good enough to match plural/feminine forms in FR and EN."""
    w = word
    for suffix in ("ements", "ement", "ations", "ation", "ments", "ment", "euses", "euse", "eurs", "eur",
                   "ives", "ive", "ies", "es", "s", "e"):
        if len(w) > len(suffix) + 3 and w.endswith(suffix):
            return w[: -len(suffix)]
    return w


def words(text: str) -> list[str]:
    return _WORD_RE.findall(text)


def tokens(text: str) -> list[str]:
    """Content tokens: folded, stemmed, without stopwords or very short words."""
    out = []
    for raw in words(text):
        raw = raw.replace("’", "'")
        if "'" in raw:  # l'Europe -> Europe, d'Israël -> Israël
            head, _, tail = raw.partition("'")
            if len(head) <= 2:
                raw = tail
        f = fold(raw)
        if len(f) < 3 or f in ALL_STOPWORDS or f.isdigit() and len(f) < 3:
            continue
        out.append(stem(f))
    return out


def proper_nouns(text: str) -> list[str]:
    """Capitalised words that are not at the start of a sentence: people, places, organisations."""
    found = []
    for sentence in split_sentences(text):
        ws = words(sentence)
        for i, w in enumerate(ws):
            w2 = w.replace("’", "'")
            if "'" in w2:
                head, _, tail = w2.partition("'")
                if len(head) <= 2:
                    w2 = tail
            if i == 0 or len(w2) < 3 or not w2[0].isupper():
                continue
            if fold(w2) in ALL_STOPWORDS:
                continue
            found.append(w2)
    return found


def numbers(text: str) -> list[str]:
    """Figures quoted in a text (amounts, percentages, counts) – useful to compare sources."""
    return re.findall(r"\b\d[\d  .,]*\s?(?:%|€|\$|millions?|milliards?|billion|million|morts?|dead|km)?", text)


def split_sentences(text: str) -> list[str]:
    parts = _SENT_RE.split(text)
    return [p.strip() for p in parts if len(p.strip()) > 25]
