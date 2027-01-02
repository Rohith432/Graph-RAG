"""Question text handling shared by the legs: tokens, stopwords, safe FTS5 queries, term coverage."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from functools import lru_cache
from typing import NamedTuple

STOPWORDS = frozenset(
    """a about after all also am an and any are as at be been before being between both but by can could did do does doing
    during each for from further had has have having he her here hers him his how i if in into is it its itself just me
    more most my no nor not now of off on once only or other our out over own same she should so some such than that the
    their them then there these they this those through to too under until up us very was we were what when where which
    while who whom whose why will with would you your yours please tell describe explain list give show
    s t d m ll re ve don doesn didn isn aren wasn weren won wouldn couldn shouldn hasn haven hadn""".split()
)  # fmt: skip

# "+" and "#" stay so that C, C++ and C# remain different names.
_TOKEN = re.compile(r"[^\W_]+[+#]*")
_POSSESSIVE = re.compile(r"['’]s\b", re.IGNORECASE)


class Token(NamedTuple):
    norm: str
    raw: str
    start: int
    end: int


def normalise(question: str) -> str:
    """Unicode and whitespace only. Case is kept: it separates names such as 'IT' and 'it'."""
    clean = question.encode("utf-8", "ignore").decode()  # lone surrogates cannot be stored or sent to SQLite
    return " ".join(unicodedata.normalize("NFKC", clean).split())


def tokens(text: str) -> list[Token]:
    text = _POSSESSIVE.sub(lambda m: " " * len(m.group()), text)  # same length: offsets stay valid
    return [Token(m.group().casefold(), m.group(), m.start(), m.end()) for m in _TOKEN.finditer(text)]


@lru_cache(maxsize=65536)
def stem(word: str) -> str:
    word = word.lower().removesuffix("'s").removesuffix("’s")
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    for suffix in ("ing", "ed", "es", "s", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith("ss"):
            word = word[: -len(suffix)]
            # "transferred" and "transfer" are one word, "called" and "call" too.
            return word[:-1] if suffix in ("ing", "ed") and re.search(r"([b-df-hj-km-np-rtv-z])\1$", word) else word
    return word


def content_terms(question: str) -> list[str]:
    terms = (t.norm.rstrip("+#") for t in tokens(question))
    return [t for t in dict.fromkeys(terms) if t not in STOPWORDS]


_SEVERAL = re.compile(
    r"\bhow many\b|\b(?:which|what|the|all|every)\s+(?:[\w-]+\s+){0,2}[\w-]*[^\Wsui]s\b.*\?|\bwho (?:all )?(?:is|was|are|were|has been|have been)\b|^\W*what (?:has|have|does|did) |\bwhat (?:software|hardware|equipment) |\bwho (?:attended|joined|spoke|participated|took part)\b|^\W*(?:list|name)\b",
    re.IGNORECASE,
)


def asks_for_several(question: str) -> bool:
    """Wording that may ask for every member of a set. Being wrong costs a few more passages, not a wrong answer."""
    return bool(_SEVERAL.search(question))


def fts_query(terms: list[str]) -> str:
    """Terms hold letters and digits only, and quoting makes AND/OR/NOT/NEAR plain words, so no FTS5 syntax survives."""
    return " OR ".join(f'"{t}"' for t in terms)


def term_coverage(terms: list[str], texts: list[str]) -> float | None:
    """Share of terms found in any of the texts, with the same tokenizer and stemmer as the keyword index."""
    if not terms:
        return None
    con = sqlite3.connect(":memory:")
    try:
        con.execute("CREATE VIRTUAL TABLE t USING fts5(text, tokenize='porter unicode61')")
        con.executemany("INSERT INTO t VALUES(?)", [(x,) for x in texts])
        found = sum(con.execute("SELECT 1 FROM t WHERE t MATCH ? LIMIT 1", (f'"{t}"',)).fetchone() is not None for t in terms)
    finally:
        con.close()
    return found / len(terms)
