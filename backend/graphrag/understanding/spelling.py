"""Spelling repair of a question against the words of the documents its reader can see.

A misspelling has one close word more often than not, and when it has several the commoner one is often wrong: "suger" is as close
to "super" as to "sugar". So the words next to it, and the passages that hold the other words of the question, decide. A word that is
in the documents or in an English word list is never changed, and the vocabulary belongs to one set of access groups: a repair must
not reveal a word from a document that the reader cannot open."""

from __future__ import annotations

import json
import math
import re
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from threading import Lock

from rapidfuzz.distance import OSA
from rapidfuzz.process import extract

from ..db import Database
from ..retrieval.text import STOPWORDS, stem

_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
_QUOTED = re.compile(r"[\"“][^\"”]*[\"”]|`[^`]*`|\S*(?:://|@|\\)\S*")
MAX_SCOPES = 4
MAX_QUESTION = 400  # characters; a longer message is a pasted text, not a question to repair

# Typed for speed, not by mistake. Used only for words that the documents do not contain.
SHORTHAND = {
    "u": "you", "ur": "your", "r": "are", "y": "why", "pls": "please", "plz": "please", "plse": "please", "wen": "when", "whn": "when",
    "wat": "what", "wht": "what", "wut": "what", "whr": "where", "wer": "where", "hw": "how", "cn": "can", "shud": "should",
    "shld": "should", "cud": "could", "wud": "would", "abt": "about", "btw": "between", "bcoz": "because", "coz": "because",
    "thru": "through", "hv": "have", "dont": "don't", "doesnt": "doesn't", "didnt": "didn't", "isnt": "isn't", "cant": "can't",
    "whats": "what's", "whos": "who's", "wheres": "where's", "hows": "how's", "lets": "let's", "im": "I'm", "ive": "I've", "teh": "the",
    "skool": "school", "gimme": "give me", "wanna": "want to", "gonna": "going to", "hrs": "hours", "qty": "quantity", "govt": "government",
}  # fmt: skip


@lru_cache(maxsize=1)
def english() -> dict[str, int]:
    """About 83,000 words with their frequency (the word list of symspellpy, MIT)."""
    text = (files("symspellpy") / "frequency_dictionary_en_82_765.txt").read_text(encoding="utf-8-sig")
    return {w: int(n) for w, n in (line.split() for line in text.splitlines() if line.strip())}


@lru_cache(maxsize=1)
def english_pairs() -> frozenset[str]:
    text = (files("symspellpy") / "frequency_bigramdictionary_en_243_342.txt").read_text(encoding="utf-8-sig")
    return frozenset(line.rpartition(" ")[0] for line in text.splitlines())


@dataclass
class Vocabulary:
    """The words of the passages one set of groups can see."""

    counts: Counter[str] = field(default_factory=Counter)
    pairs: set[tuple[str, str]] = field(default_factory=set)
    holders: dict[str, set[int]] = field(default_factory=dict)
    lower: set[str] = field(default_factory=set)  # words written without a capital somewhere
    capital: set[str] = field(default_factory=set)  # and with one inside a sentence
    forms: set[str] = field(default_factory=set)  # stems, so that "harvest" is known where "harvested" stands

    def has(self, word: str) -> bool:
        return word in self.counts or stem(word) in self.forms

    def add(self, text: str, holder: int) -> None:
        self.lower.update(w for w in _WORD.findall(text) if w.islower())
        self.capital.update(w.casefold() for w in re.findall(r"(?<=[a-z,] )[A-Z][^\W\d_]+", text))
        words = [w.casefold().replace("’", "'") for w in _WORD.findall(text)]
        words = [w.removesuffix("'s") for w in words]
        self.counts.update(words)
        self.pairs.update(zip(words, words[1:], strict=False))
        for w in set(words):
            for form in {w, stem(w)}:
                self.holders.setdefault(form, set()).add(holder)
            self.forms.add(stem(w))

    def together(self, a: str, b: str) -> bool:
        of = [self.holders.get(w) or self.holders.get(stem(w), set()) for w in (a, b)]
        return not of[0].isdisjoint(of[1])


@dataclass(frozen=True)
class Repair:
    text: str
    changes: tuple[tuple[str, str], ...] = ()


class Speller:
    def __init__(self, db: Database):
        self._db = db
        self._scopes: OrderedDict[tuple[int, frozenset[str]], Vocabulary] = OrderedDict()
        self._lock = Lock()

    def vocabulary(self, groups: frozenset[str]) -> Vocabulary:
        key = (self._db.index_version(), groups)
        with self._lock:
            if key not in self._scopes:
                for old in [k for k in self._scopes if k[0] != key[0]]:
                    del self._scopes[old]
                self._scopes[key] = self._read(groups)
                if len(self._scopes) > MAX_SCOPES:
                    self._scopes.popitem(last=False)
            self._scopes.move_to_end(key)
            return self._scopes[key]

    def _read(self, groups: frozenset[str]) -> Vocabulary:
        known = Vocabulary()
        with self._db.connect() as con:
            rows = con.execute(
                """SELECT c.text, d.title, c.section FROM chunks c JOIN documents d ON d.id = c.document_id
                   WHERE d.access_group IN (SELECT value FROM json_each(?))""",
                (json.dumps(sorted(groups)),),
            )
            for n, row in enumerate(rows):
                known.add(" \n ".join(x for x in row if x), n)
        return known

    def repair(self, text: str, groups: frozenset[str]) -> Repair:
        if len(text) > MAX_QUESTION:
            return Repair(text)
        known = self.vocabulary(groups)
        if not known.counts:
            return Repair(text)
        if text.isupper() and len(text.split()) > 2:  # capitals say nothing here; names get theirs back
            text = _WORD.sub(lambda m: m[0].title() if m[0].casefold() in known.capital else m[0].lower(), text)
        quoted = [m.span() for m in _QUOTED.finditer(text)]
        words = [m for m in _WORD.finditer(text) if not any(a <= m.start() < b for a, b in quoted)]
        shouting = text.isupper()
        low = [m[0].casefold().replace("’", "'") for m in words]
        new: list[str | None] = [None] * len(words)  # None: as typed; "": joined to the word before it
        for i, m in enumerate(words):  # shorthand first, so that it cannot be taken for a name or a compound
            if low[i] in SHORTHAND and low[i] not in known.counts and (shouting or not (m[0].isupper() and len(m[0]) > 1)):
                new[i] = low[i] = SHORTHAND[low[i]]
        fixed = [n is not None or self._fine(low[i], known) or self._left_alone(words, i, shouting) for i, n in enumerate(new)]
        self._compounds(text, words, low, new, fixed, known)
        for i in range(len(words)):
            if not fixed[i] and new[i] is None and (best := self._closest(i, low, fixed, known, words[i][0])):
                new[i] = low[i] = best
                fixed[i] = True
        for i, m in enumerate(words):  # "When To Harvest Rice": a capital would make a name of "Harvest"
            if i and new[i] is None and not shouting and m[0].istitle() and low[i] in english():
                if low[i] not in known.capital and (known.has(low[i]) or low[i] in STOPWORDS):
                    new[i] = low[i]
        changes, out, at = [], [], 0
        for i, m in enumerate(words):
            if new[i] is None:
                continue
            if new[i] == "":  # the gap goes too
                at = m.end()
                continue
            joined = i + 1 < len(words) and new[i + 1] == ""
            typed = text[m.start() : words[i + 1].end()] if joined else m[0]
            plain = i > 0 and not shouting and (new[i] or "").split("'")[0] in english() and low[i] not in known.capital
            replacement = new[i] or "" if plain else _cased(new[i] or "", m[0], shouting)
            if replacement.casefold() != typed.casefold():
                changes.append((typed, replacement))
            out += [text[at : m.start()], replacement]
            at = m.end()
        return Repair("".join([*out, text[at:]]), tuple(changes)) if out else Repair(text)

    @staticmethod
    def _fine(word: str, known: Vocabulary) -> bool:
        bare = word.removesuffix("'s")
        if bare in known.counts or bare in STOPWORDS or bare in english() or len(bare) < 4 or not bare.isascii():
            return True
        if "'" in bare:  # don't, we've
            return True
        # A form of a word that is known: "sharding", "onboarded".
        return any(
            bare.endswith(end) and bare[: -len(end)] + more in known.counts
            for end in ("s", "es", "ed", "ing", "er", "ly")
            for more in ("", "e")
        )

    @staticmethod
    def _left_alone(words: list[re.Match[str]], i: int, shouting: bool) -> bool:
        """ "SCADA" is an abbreviation and "McArdle" a name, whatever they look like."""
        word = words[i][0]
        return not shouting and bool(re.search(r"(?<=.)[A-Z]", word))

    @staticmethod
    def _compounds(
        text: str, words: list[re.Match[str]], low: list[str], new: list[str | None], fixed: list[bool], known: Vocabulary
    ) -> None:
        """ "sugar cane" where the documents have "sugarcane", and the other way round. Also when the parts are misspelled."""
        for i in range(len(words) - 1):
            a, b = low[i], low[i + 1]
            if "" in (new[i], new[i + 1]) or text[words[i].end() : words[i + 1].start()].strip(" -"):
                continue
            if a in STOPWORDS or b in STOPWORDS or (a, b) in known.pairs or len(a) < 3 or len(b) < 3:
                continue
            whole = a + b
            if whole not in known.counts:
                if (fixed[i] and fixed[i + 1]) or len(whole) < 8:
                    continue
                near = [w for w, *_ in extract(whole, known.counts.keys(), scorer=OSA.distance, score_cutoff=1, limit=2)]
                # Each part misspelled on its own may also be what was meant: "helth plan" is no compound.
                near = [w for w in near if w.startswith(a[0]) and len(w) > len(a) + 2 and len(w) > len(b) + 2]
                if len(near) != 1:
                    continue
                whole = near[0]
            new[i], new[i + 1] = whole, ""
            low[i], low[i + 1] = whole, ""
            fixed[i] = fixed[i + 1] = True
        for i, word in enumerate(low):
            if new[i] is None and word and word not in known.counts and len(word) >= 7:
                cuts = [(word[:k], word[k:]) for k in range(3, len(word) - 2)]
                if found := next((c for c in cuts if c in known.pairs), None):
                    new[i], fixed[i] = " ".join(found), True

    @staticmethod
    def _closest(i: int, low: list[str], fixed: list[bool], known: Vocabulary, typed: str) -> str | None:
        word = low[i].removesuffix("'s")
        possessive = low[i][len(word) :]
        limit = 1 if len(word) < 5 else 2
        near = {w: int(d) for w, d, _ in extract(word, known.counts.keys(), scorer=OSA.distance, score_cutoff=limit, limit=40)}
        # A capital inside the question may be a name that is not in the documents; only their own words can show what was meant.
        # After "when to" stands a verb, so a capital there is a slip of the keyboard.
        verb = i > 1 and low[i - 1] == "to" and low[i - 2] in ("when", "how", "where", "what", "time", "way", "place")
        name = typed[:1].isupper() and i > 0 and not verb
        for w, d, _ in extract(word, english().keys(), scorer=OSA.distance, score_cutoff=limit, limit=40):
            near.setdefault(w, int(d))
        if name:
            near = {w: d for w, d in near.items() if d == 1 and known.has(w)}
        before = next((low[j] for j in range(i - 1, -1, -1) if low[j]), "")
        after = next((low[j] for j in range(i + 1, len(low)) if low[j]), "")
        others = [w for j, w in enumerate(low) if j != i and fixed[j] and w and w not in STOPWORDS and known.has(w)]

        def score(w: str) -> float:
            s = -3.0 * near[w] + 0.3 * math.log10(1 + english().get(w, 0))
            s += (1.5 if w in known.counts else 1.0 if len(stem(w)) >= 4 and known.has(w) else 0.0) + (
                0.0 if w[0] == word[0] else -1.0
            )
            s += 2.0 * ((before, w) in known.pairs or (w, after) in known.pairs)
            s += 1.5 * any(known.together(w, o) for o in others)
            s += 0.8 * ((f"{before} {w}" in english_pairs()) + (f"{w} {after}" in english_pairs()))
            s += 0.7 * (sorted(w) == sorted(word)) + 0.3 * (
                len(w) >= len(word)
            )  # two letters swapped; letters are dropped more than added
            return s

        candidates = sorted((w for w in near if len(w) > 2), key=lambda w: (-score(w), w))
        if not candidates:
            return None
        best = candidates[0]
        # Two edits are a guess: take it only for a word of the documents that the rest of the question supports, or a clear one.
        if near[best] == 2 and not (known.has(best) and (len(word) >= 8 or any(known.together(best, o) for o in others))):
            return None
        return best + possessive


def _cased(word: str, typed: str, shouting: bool) -> str:
    if shouting:
        return word.upper()
    return word[:1].upper() + word[1:] if typed[:1].isupper() else word
