"""Link the question to entities the reader can see: exact and alias names, then close spellings, then embeddings."""

from __future__ import annotations

import re
from collections.abc import Iterable

import numpy as np
from rapidfuzz import fuzz, process

from ..interfaces import Embedder
from ..models import Entity, LinkedEntity
from .text import STOPWORDS, Token, tokens

ALIAS_SCORE = 0.95
NO_SUFFIX_SCORE = 0.9  # "Acme" for "Acme Corp"
LEGAL_SUFFIXES = frozenset("inc incorporated corp corporation co company ltd limited llc plc gmbh ag sa".split())
MAX_NGRAM = 10
FUZZY_NGRAM = 4
FUZZY_MIN_LEN = 5
MAX_FUZZY_GRAMS = 60  # bounds the work for very long questions
EMBEDDING_MIN = 0.5  # starting value, not tuned
EMBEDDING_MAX_LINKS = 3
_DIGITS = re.compile(r"\d+")


def _needs_same_case(key: str) -> bool:
    """Short names and stopword names ('IT', 'US', 'Go', 'The Who') collide with ordinary words."""
    return len(key) <= 3 or all(w in STOPWORDS for w in key.split())


def _fuzzy_ok(gram: str, name: str, ratio: float) -> bool:
    if _DIGITS.findall(gram) != _DIGITS.findall(name):  # 'Model 4' is not a misspelt 'Model 5'
        return False
    return ratio >= (90 if min(len(gram), len(name)) < 9 else 87)


class NameIndex:
    """Names and aliases of one permission scope at one index version."""

    def __init__(self, entities: dict[str, Entity]):
        self.entities = entities
        # normalised name -> entity id -> (method, score, spellings as written)
        self._names: dict[str, dict[str, tuple[str, float, set[str]]]] = {}
        self._longest = 1
        self._vectors: np.ndarray | None = None
        for e in entities.values():
            self._add(e, e.name, "exact", 1.0)
            for alias in e.aliases:
                self._add(e, alias, "alias", ALIAS_SCORE)
        self._fuzzy_names = [k for k in self._names if len(k) >= FUZZY_MIN_LEN]

    def _add(self, e: Entity, name: str, method: str, score: float) -> None:
        words = tokens(name)
        if len(words) > 1 and words[0].norm in ("the", "a", "an"):
            words = words[1:]
        self._put(e, words, method, score)
        if len(words) > 1 and e.type == "ORGANIZATION" and words[-1].norm in LEGAL_SUFFIXES:
            self._put(e, words[:-1], "alias", min(score, NO_SUFFIX_SCORE))

    def _put(self, e: Entity, words: list[Token], method: str, score: float) -> None:
        if not words:
            return
        key, cased = " ".join(w.norm for w in words), " ".join(w.raw for w in words)
        slot = self._names.setdefault(key, {})
        old = slot.get(e.id)
        spellings = (old[2] if old else set()) | {cased}
        slot[e.id] = (*(old[:2] if old and old[1] >= score else (method, score)), spellings)
        self._longest = min(MAX_NGRAM, max(self._longest, len(words)))

    def link(self, question: str, embedder: Embedder, question_vector, limit: int) -> list[LinkedEntity]:
        """question_vector is a zero-argument callable, so string matches never cost an embedding."""
        words = tokens(question)
        used = [False] * len(words)
        found: dict[str, LinkedEntity] = {}

        def take(i: int, n: int, matches: dict[str, tuple[str, float]]) -> None:
            used[i : i + n] = [True] * n
            text = question[words[i].start : words[i + n - 1].end]
            for eid, (method, score) in matches.items():
                share = score / len(matches)  # an ambiguous name splits its weight over every candidate
                if eid not in found or found[eid].score < share:
                    found[eid] = LinkedEntity(entity=self.entities[eid], matched_text=text, method=method, score=share)

        for n in range(min(self._longest, len(words)), 0, -1):
            for i in range(len(words) - n + 1):
                if any(used[i : i + n]):
                    continue
                gram = words[i : i + n]
                key, cased = " ".join(w.norm for w in gram), " ".join(w.raw for w in gram)
                strict = _needs_same_case(key)
                matches = {e: (m, s) for e, (m, s, sp) in self._names.get(key, {}).items() if not strict or cased in sp}
                if matches:
                    take(i, n, matches)
        for i, n, matches in self._fuzzy(words, used):
            if not any(used[i : i + n]):
                take(i, n, matches)
        links: Iterable[LinkedEntity] = found.values()
        # A hashing embedder only measures shared words, which the steps above already covered.
        if not found and embedder.semantic and self.entities and words:
            links = self._by_embedding(question, embedder, question_vector())
        return sorted(links, key=lambda x: (-x.score, -x.entity.mention_count, x.entity.id))[:limit]

    def _fuzzy(self, words: list[Token], used: list[bool]) -> list[tuple[int, int, dict[str, tuple[str, float]]]]:
        grams = [
            (i, n, " ".join(w.norm for w in words[i : i + n]))
            for n in range(1, FUZZY_NGRAM + 1)
            for i in range(len(words) - n + 1)
            if not any(used[i : i + n]) and words[i].norm not in STOPWORDS and words[i + n - 1].norm not in STOPWORDS
        ]
        grams = [g for g in grams if len(g[2]) >= FUZZY_MIN_LEN][:MAX_FUZZY_GRAMS]
        if not grams or not self._fuzzy_names:
            return []
        ratios = process.cdist([g[2] for g in grams], self._fuzzy_names, scorer=fuzz.ratio, score_cutoff=87, dtype=np.float32)
        out = []
        for (i, n, gram), row in zip(grams, ratios, strict=True):
            hits = [(float(row[j]), self._fuzzy_names[j]) for j in np.flatnonzero(row)]
            hits = [h for h in hits if _fuzzy_ok(gram, h[1], h[0])]
            if hits:
                best = max(h[0] for h in hits)
                ids = {eid for ratio, name in hits if ratio == best for eid in self._names[name]}
                out.append((best, n, i, {eid: ("fuzzy", 0.9 * best / 100) for eid in sorted(ids)}))
        out.sort(key=lambda x: (-x[0], -x[1], x[2]))
        return [(i, n, matches) for _, n, i, matches in out]

    def _by_embedding(self, question: str, embedder: Embedder, vector: np.ndarray) -> list[LinkedEntity]:
        everyone = list(self.entities.values())
        if self._vectors is None:
            # Embeds the names this scope sees. The entity_vectors table is global, so a name that only a hidden
            # document uses could influence the ranking there.
            self._vectors = embedder.embed([e.name for e in everyone])
        sims = self._vectors @ vector
        top = [j for j in np.argsort(-sims, kind="stable")[:EMBEDDING_MAX_LINKS] if sims[j] >= EMBEDDING_MIN]
        return [
            LinkedEntity(entity=everyone[j], matched_text=question, method="embedding", score=min(1.0, float(sims[j])))
            for j in top
        ]
