"""Evaluation metrics as pure functions. Definitions follow research/notes/R5-retrieval-evaluation.md."""

from __future__ import annotations

import csv
import math
import re
from collections import Counter, defaultdict
from collections.abc import Hashable, Iterable, Mapping, Sequence
from typing import Any, NamedTuple

import numpy as np
from rapidfuzz import fuzz

from .corpus_text import normalise

FUZZY_QUOTE = 90  # partial-match score accepted for text that went through OCR


class PRF(NamedTuple):
    precision: float
    recall: float
    f1: float


def _ratio(part: float, whole: float) -> float:
    return part / whole if whole else 0.0


def prf(tp: int, predicted: int, gold: int) -> PRF:
    p, r = _ratio(tp, predicted), _ratio(tp, gold)
    return PRF(p, r, _ratio(2 * p * r, p + r))


# ---------- text matching ----------
def contains(text: str, phrase: str) -> bool:
    """Whole-word containment, ignoring case, punctuation and line breaks."""
    phrase = normalise(phrase)
    return bool(phrase) and f" {phrase} " in f" {normalise(text)} "


def _cells(quote: str) -> list[str]:
    """Values of a table row, CSV row or JSON fragment; [] for prose."""
    if "|" in quote:
        cells = quote.split("|")
    elif re.search(r'"\w+": ["\[]', quote):
        cells = re.findall(r'"([^"]*)"', re.sub(r'"[^"]*"\s*:', " ", quote))
    elif len(re.findall(r",(?=\S)", quote)) >= 3:
        cells = next(csv.reader([quote]))
    else:
        return []
    return [cell for cell in map(normalise, cells) if cell]


def quote_in(quote: str, text: str, *, ocr: bool = False) -> bool:
    """True if the chunk text holds the gold span. Structured rows match when their values follow each other in order,
    with room for a column or key name in between, because parsers render tables and JSON differently."""
    if contains(text, quote):
        return True
    if cells := _cells(quote):
        between = r"\b.{0,40}?\b"
        return bool(re.search(r"\b" + between.join(map(re.escape, cells)) + r"\b", normalise(text)))
    if ocr:
        a, b = normalise(quote), normalise(text)
        return len(b) >= len(a) and fuzz.partial_ratio(a, b) >= FUZZY_QUOTE
    return False


def spans_overlap(quote: str, gold: str, min_words: int = 4) -> bool:
    """One span contains the other; very short spans must match exactly."""
    a, b = normalise(quote), normalise(gold)
    if a == b:
        return bool(a)
    short, long = sorted((a, b), key=len)
    return len(short.split()) >= min_words and f" {short} " in f" {long} "


# ---------- extraction ----------
def resolve(name: str, names: Mapping[Hashable, Iterable[str]], *, partial: bool = False) -> Hashable | None:
    """Gold entity whose name or alias equals `name`; with `partial`, also a unique one whose words include or are included."""
    wanted = normalise(name)
    exact = [key for key, forms in names.items() if wanted in {normalise(form) for form in forms}]
    if exact:
        return exact[0]
    words = set(wanted.split())
    if not partial or not words:
        return None
    near = [
        key for key, forms in names.items()
        if any((w := set(normalise(form).split())) and (w <= words or words <= w) for form in forms)
    ]  # fmt: skip
    return near[0] if len(near) == 1 else None


def set_counts(predicted: set, gold: set, ignore: Iterable = ()) -> tuple[int, int, int]:
    """(true positives, scored predictions, gold). Ignored items count neither for nor against the system."""
    ignored = set(ignore) - gold
    return len(predicted & gold), len(predicted - ignored), len(gold)


def micro(counts: Iterable[tuple[int, int, int]]) -> PRF:
    columns = list(zip(*counts, strict=True)) or [(0,), (0,), (0,)]
    return prf(*(sum(column) for column in columns))


# ---------- entity resolution ----------
def _groups(assignment: Mapping[Hashable, Hashable]) -> dict[Hashable, set]:
    groups: dict[Hashable, set] = defaultdict(set)
    for item, cluster in assignment.items():
        groups[cluster].add(item)
    return groups


def pairwise(predicted: Mapping[Hashable, Hashable], gold: Mapping[Hashable, Hashable]) -> PRF:
    """Over pairs of mentions placed together. Both arguments map the same mentions to a cluster."""
    joint = Counter((predicted[item], gold[item]) for item in gold)
    pairs = [
        sum(math.comb(n, 2) for n in c.values()) for c in (joint, Counter(predicted[i] for i in gold), Counter(gold.values()))
    ]
    return prf(*pairs)


def b_cubed(predicted: Mapping[Hashable, Hashable], gold: Mapping[Hashable, Hashable]) -> PRF:
    if not gold:
        return PRF(0.0, 0.0, 0.0)
    system, truth = _groups({item: predicted[item] for item in gold}), _groups(gold)
    p = r = 0.0
    for item in gold:
        mine, right = system[predicted[item]], truth[gold[item]]
        p += len(mine & right) / len(mine)
        r += len(mine & right) / len(right)
    p, r = p / len(gold), r / len(gold)
    return PRF(p, r, _ratio(2 * p * r, p + r))


def duplicate_entity_rate(matches: Mapping[Hashable, Hashable]) -> float:
    """Graph entity -> gold entity. Share of matched graph entities that are surplus copies of the same gold entity."""
    return _ratio(len(matches) - len(set(matches.values())), len(matches))


def provenance_coverage(items: Sequence[Sequence[tuple[str, str]]]) -> float:
    """Each item lists (quote, chunk text). Share of items with at least one quote, all of them verbatim in their chunk."""
    return _ratio(sum(bool(rows) and all(quote and quote in text for quote, text in rows) for rows in items), len(items))


# ---------- retrieval ----------
# A ranking is a list of sets: the gold facts each ranked chunk supports (empty = irrelevant).
def facts_in(document: str, text: str, evidence: Iterable[Mapping[str, Any]], ocr_documents: Iterable[str] = ()) -> set[int]:
    """Gold facts supported by a chunk. Rows with the same fact number are alternatives; no quote means any part of the document."""
    return {
        row["fact"] for row in evidence
        if row["document"] == document and (row["quote"] is None or quote_in(row["quote"], text, ocr=document in ocr_documents))
    }  # fmt: skip


def recall_at(ranking: Sequence[set[int]], facts: int, k: int) -> float:
    return _ratio(len(set().union(*ranking[:k])), facts)


def precision_at(ranking: Sequence[set[int]], k: int) -> float:
    return sum(bool(found) for found in ranking[:k]) / k


def hit_at(ranking: Sequence[set[int]], k: int) -> float:
    return float(any(ranking[:k]))


def reciprocal_rank(ranking: Sequence[set[int]], k: int) -> float:
    return next((1 / rank for rank, found in enumerate(ranking[:k], 1) if found), 0.0)


def all_evidence_at(ranking: Sequence[set[int]], facts: int, k: int) -> float:
    return float(recall_at(ranking, facts, k) == 1.0)


def _dcg(ranking: Sequence[set[int]], k: int) -> float:
    seen: set[int] = set()
    total = 0.0
    for rank, found in enumerate(ranking[:k], 1):
        total += len(found - seen) / math.log2(rank + 1)
        seen |= found
    return total


def ndcg_at(ranking: Sequence[set[int]], available: Sequence[set[int]], k: int) -> float:
    """Gain = facts not seen at a higher rank. The ideal order is greedy over every chunk in the index (`available`)."""
    ideal: list[set[int]] = []
    seen: set[int] = set()
    rest = [found for found in available if found]
    while rest and (best := max(rest, key=lambda found: len(found - seen))) - seen:
        ideal.append(best)
        seen |= best
    return min(1.0, _ratio(_dcg(ranking, k), _dcg(ideal, k)))


# ---------- paths ----------
def path_prf(paths: Iterable[set], gold: set) -> PRF:
    """Edges of the returned path that best matches the gold path."""
    return max((prf(len(path & gold), len(path), len(gold)) for path in paths), key=lambda s: s.f1, default=PRF(0.0, 0.0, 0.0))


# ---------- answers ----------
def abstention(abstained: Sequence[bool], answerable: Sequence[bool]) -> dict[str, float]:
    right = sum(a and not b for a, b in zip(abstained, answerable, strict=True))
    wrong = sum(a and b for a, b in zip(abstained, answerable, strict=True))
    return {
        "precision": _ratio(right, right + wrong),
        "recall": _ratio(right, sum(not b for b in answerable)),
        "false_abstain_rate": _ratio(wrong, sum(answerable)),
    }


def without_markers(answer: str) -> str:
    return re.sub(r"\[\d{1,2}(?:, ?\d{1,2})*\]", " ", answer)  # citation markers are not answer words


def answer_containment(answer: str, gold: Sequence[Sequence[str]]) -> float:
    """Share of the required items of which any alias occurs. Bare yes/no only counts as the first word."""
    text = without_markers(answer)
    first = normalise(text).split(" ")[0]
    found = sum(
        any(first == normalise(a) if normalise(a) in ("yes", "no") else contains(text, a) for a in aliases) for aliases in gold
    )
    return _ratio(found, len(gold))


def _answer_words(text: str) -> list[str]:
    return [word for word in normalise(text).split() if word not in ("a", "an", "the")]


def exact_match(answer: str, gold: Sequence[Sequence[str]]) -> float:
    """Only defined for questions with one required item; longer lists are scored by containment."""
    return float(len(gold) == 1 and any(_answer_words(without_markers(answer)) == _answer_words(alias) for alias in gold[0]))


def token_f1(answer: str, gold: Sequence[Sequence[str]]) -> float:
    """SQuAD-style word overlap with the best alias; the items of a list answer are joined by their first alias."""
    options = gold[0] if len(gold) == 1 else [" ".join(aliases[0] for aliases in gold)]
    words = Counter(_answer_words(without_markers(answer)))
    best = 0.0
    for option in options:
        target = Counter(_answer_words(option))
        best = max(best, prf((words & target).total(), words.total(), target.total()).f1)
    return best


def citation_validity(citations: Sequence[tuple[str, str]], chunks: Mapping[str, str]) -> float:
    """(chunk id, quote) pairs: share that point at returned evidence and quote it verbatim. An integrity check, not quality."""
    return _ratio(sum(bool(quote) and quote in chunks.get(chunk, "") for chunk, quote in citations), len(citations))


def citation_prf(
    quotes: Sequence[tuple[str, str]], evidence: Sequence[Mapping[str, Any]], ocr_documents: Iterable[str] = ()
) -> PRF:
    """(document, quote) citations against gold spans: precision over citations, recall over gold facts."""

    def supports(document: str, quote: str) -> set[int]:
        near = {
            row["fact"] for row in evidence if row["document"] == document and row["quote"] and spans_overlap(quote, row["quote"])
        }
        return near | facts_in(document, quote, evidence, ocr_documents)

    found = [supports(document, quote) for document, quote in quotes]
    p = _ratio(sum(bool(facts) for facts in found), len(found))
    r = _ratio(len(set().union(*found)), len({row["fact"] for row in evidence}))
    return PRF(p, r, _ratio(2 * p * r, p + r))


# ---------- statistics ----------
def cluster_bootstrap(
    a: Sequence[float], b: Sequence[float], clusters: Sequence[Hashable], *, samples: int = 10_000, seed: int = 0
) -> dict[str, float]:
    """As paired_bootstrap, but resamples whole clusters, because turns of one conversation are not independent."""
    differences = defaultdict(list)
    for x, y, cluster in zip(a, b, clusters, strict=True):
        differences[cluster].append(x - y)
    if not differences:
        raise ValueError("no paired observations")
    sums, sizes = (np.asarray([f(row) for row in differences.values()], float) for f in (sum, len))
    chosen = np.random.default_rng(seed).integers(0, len(sums), (samples, len(sums)))
    low, high = np.percentile(sums[chosen].sum(axis=1) / sizes[chosen].sum(axis=1), [2.5, 97.5])
    return {"difference": float(sums.sum() / sizes.sum()), "low": float(low), "high": float(high)}


def paired_bootstrap(a: Sequence[float], b: Sequence[float], *, samples: int = 10_000, seed: int = 0) -> dict[str, float]:
    """Mean of a - b with a 95% percentile interval over resampled questions."""
    differences = np.asarray(a, float) - np.asarray(b, float)
    if not len(differences):
        raise ValueError("no paired observations")
    rng = np.random.default_rng(seed)
    means = differences[rng.integers(0, len(differences), (samples, len(differences)))].mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return {"difference": float(differences.mean()), "low": float(low), "high": float(high)}


def paired_randomisation(a: Sequence[float], b: Sequence[float], *, samples: int = 10_000, seed: int = 0) -> float:
    """Two-sided sign-flip p-value. Exact when there are few enough non-zero differences to enumerate."""
    differences = np.asarray(a, float) - np.asarray(b, float)
    differences = differences[differences != 0]
    n = len(differences)
    if not n:
        return 1.0
    observed = abs(differences.sum()) - 1e-9
    if 2**n <= samples:
        signs = 1 - 2 * ((np.arange(2**n)[:, None] >> np.arange(n)) & 1)
        return float((abs(signs @ differences) >= observed).mean())
    signs = np.random.default_rng(seed).choice([-1, 1], (samples, n))
    return float(((abs(signs @ differences) >= observed).sum() + 1) / (samples + 1))


def holm(p_values: Mapping[str, float]) -> dict[str, float]:
    """Holm-adjusted p-values for several comparisons."""
    adjusted, running = {}, 0.0
    for rank, (name, p) in enumerate(sorted(p_values.items(), key=lambda item: item[1])):
        running = max(running, min(1.0, p * (len(p_values) - rank)))
        adjusted[name] = running
    return adjusted
