"""Relationship logic without a database: merging statements, validity intervals, conflicts and supersession.

The same functions run when the graph is rebuilt and when a read recomputes it from the evidence a reader may see.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import NamedTuple

from ..ontology import RELATIONS
from .resolution import stable_id

MAX_CONFIDENCE = 0.99
TIMELESS = frozenset({"BORN_IN", "BORN_ON", "FOUNDED_ON"})  # a later date cannot replace an earlier value
CONTAINMENT = frozenset({"LOCATED_IN", "PART_OF"})
REASONS = {
    "functional": "The sources give different values for a relationship that has one value at a time.",
    "inverse_functional": "The sources name different subjects for a relationship that only one can hold at a time.",
    "polarity": "One source states this relationship and another denies it.",
}
_DATE = re.compile(r"\d{4}(-\d{2}(-\d{2})?)?")
_FORMER = re.compile(r"\b(former|formerly|ex|previous|previously|past|onetime|erstwhile)\b", re.I)


class Statement(NamedTuple):
    """What one evidence row says, apart from who and what it is about."""

    sha256: str  # of the document: identical files count once
    confidence: float
    raw_predicate: str
    role: str | None
    valid_from: str | None
    valid_to: str | None

    @property
    def former(self) -> bool:
        return is_former(self.role, self.raw_predicate)


@dataclass(slots=True)
class Fact:
    id: str
    subject_id: str
    relation: str
    object_id: str | None
    literal: str | None
    polarity: str
    raw_predicate: str = ""
    role: str | None = None
    valid_from: str | None = None
    valid_to: str | None = None
    confidence: float = 0.0
    support: int = 0
    status: str = "active"

    @property
    def former(self) -> bool:
        return is_former(self.role, self.raw_predicate)

    def describe(self, statements: Sequence[Statement]) -> None:
        self.raw_predicate, self.role, self.valid_from, self.valid_to = merge_qualifiers(statements)
        self.confidence, self.support = combine_confidence((s.sha256, s.confidence) for s in statements)


class FactConflict(NamedTuple):
    id: str
    kind: str
    fact_ids: tuple[str, ...]


def is_former(role: str | None, raw_predicate: str) -> bool:
    return bool(_FORMER.search(f"{role or ''} {raw_predicate}"))


def clean_interval(start: str | None, end: str | None) -> tuple[str | None, str | None]:
    """Malformed dates are ignored, and so is an interval that ends before it starts."""
    start, end = (v if v and _DATE.fullmatch(v) else None for v in (start, end))
    return (None, None) if start and end and _before(end, start) else (start, end)


def combine_confidence(items: Iterable[tuple[str, float]]) -> tuple[float, int]:
    """Noisy-or over distinct document contents, and how many there are."""
    best: dict[str, float] = {}
    for sha, confidence in items:
        best[sha] = max(best.get(sha, 0.0), confidence)
    doubt = 1.0
    for c in sorted(best.values()):
        doubt *= 1 - min(max(c, 0.0), 1.0)
    return round(min(1 - doubt, MAX_CONFIDENCE), 6), len(best)


def _most_common(values: Iterable[str | None]) -> str | None:
    counts = Counter(v for v in values if v)
    return min(counts, key=lambda v: (-counts[v], v)) if counts else None


def merge_qualifiers(statements: Sequence[Statement]) -> tuple[str, str | None, str | None, str | None]:
    """(raw_predicate, role, valid_from, valid_to). A statement that says 'former' decides the wording."""
    worded = [s for s in statements if s.former] or statements
    start = _most_common(s.valid_from for s in statements)
    end = _most_common(s.valid_to for s in statements)
    if start and end and _before(end, start):  # taken from different statements that do not fit together
        start, end = min((s.valid_from or "", s.valid_to or "") for s in statements if s.valid_from or s.valid_to)
    return _most_common(s.raw_predicate for s in worded) or "", _most_common(s.role for s in worded), start or None, end or None


# ---------- time ----------
def _before(a: str, b: str) -> bool:
    """Strictly earlier at the coarser of the two precisions."""
    n = min(len(a), len(b))
    return a[:n] < b[:n]


def has_periods(relation: str) -> bool:
    return RELATIONS[relation].functional and relation not in TIMELESS


def split_by_validity(relation: str, statements: Sequence[Statement]) -> list[tuple[str, list[Statement]]]:
    """Groups of statements that can describe one period, each with a label that is empty when there is only one group.

    Undated statements join the only dated period, or stay apart when there are several.
    """
    if not has_periods(relation):
        return [("", list(statements))]
    dated = [s for s in statements if s.valid_from or s.valid_to]
    dated.sort(key=lambda s: (s.valid_from or "", s.valid_to or "~", *(str(x) for x in s)))
    undated = [s for s in statements if not (s.valid_from or s.valid_to)]
    groups: list[list[Statement]] = []
    end = ""
    for s in dated:
        # "~" sorts after every digit and "-", so "2015~" is the end of 2015 and "~" is an open end.
        if groups and not (s.valid_from and end != "~" and _before(end.rstrip("~"), s.valid_from)):
            groups[-1].append(s)
            end = max(end, f"{s.valid_to or ''}~")
        else:
            groups.append([s])
            end = f"{s.valid_to or ''}~"
    if len(groups) <= 1:
        return [("", dated + undated)]
    out = [(f"{g[0].valid_from or ''}|{max((s.valid_to or '~') for s in g)}", g) for g in groups]
    return out + ([("undated", undated)] if undated else [])


def order_in_time(a: Fact, b: Fact) -> int | None:
    """-1: the text puts a before b; 1: after; 0: they clash or nothing orders them; None: both over, order unknown."""
    if a.relation in TIMELESS:
        return 0
    for x, y, sign in ((a, b, -1), (b, a, 1)):
        if x.valid_to and y.valid_from:
            instant = x.valid_from == x.valid_to or y.valid_from == y.valid_to
            if _before(x.valid_to, y.valid_from) or (not instant and not _before(y.valid_from, x.valid_to)):
                return sign  # handover within one year or month counts as no overlap
    if a.valid_from and b.valid_from:
        if _before(a.valid_from, b.valid_from):
            first, second, sign = a, b, -1
        elif _before(b.valid_from, a.valid_from):
            first, second, sign = b, a, 1
        else:
            return 0
        return 0 if first.valid_to or (second.former and not first.former) else sign
    over_a, over_b = bool(a.valid_to or a.former), bool(b.valid_to or b.former)
    if over_a != over_b:
        ended, current, sign = (a, b, -1) if over_a else (b, a, 1)
        return 0 if ended.valid_to and current.valid_from else sign
    if not over_a:
        return 0
    if a.valid_to and b.valid_to:
        for x, y, sign in ((a, b, -1), (b, a, 1)):
            if _before(x.valid_to, y.valid_to):
                return 0 if y.valid_from else sign
        return 0
    return None


# ---------- conflicts ----------
def _containment(facts: Iterable[Fact], is_location: Callable[[str], bool]) -> Callable[[str, str], bool]:
    parents: dict[str, set[str]] = defaultdict(set)
    for f in facts:
        if f.relation in CONTAINMENT and f.polarity == "positive" and f.object_id:
            if is_location(f.subject_id) and is_location(f.object_id):
                parents[f.subject_id].add(f.object_id)

    def within(inner: str, outer: str) -> bool:
        seen, todo = {inner}, [inner]
        while todo:
            for p in parents.get(todo.pop(), ()):
                if p == outer:
                    return True
                if p not in seen:
                    seen.add(p)
                    todo.append(p)
        return False

    return lambda a, b: within(a, b) or within(b, a)


def judge(facts: Sequence[Fact], is_location: Callable[[str], bool]) -> list[FactConflict]:
    """Set the status of every fact and return the conflicts."""
    nested = _containment(facts, is_location)
    groups: dict[tuple[str, ...], list[Fact]] = defaultdict(list)
    for f in facts:
        f.status = "active"
        relation = RELATIONS[f.relation]
        if f.relation == "OTHER":
            continue
        value = f.object_id or f"={f.literal}"
        groups["polarity", f.relation, f.subject_id, value].append(f)
        if f.polarity == "positive":
            if relation.functional:
                groups["functional", f.relation, f.subject_id].append(f)
            if relation.inverse_functional:
                groups["inverse_functional", f.relation, value].append(f)

    disputed: set[str] = set()
    superseded: set[str] = set()
    conflicts = []
    for key, members in sorted(groups.items()):
        clash: set[str] = set()
        for a, b in combinations(members, 2):
            if _compatible(key[0], a, b, nested):
                continue
            order = order_in_time(a, b)
            if order == 0:
                clash |= {a.id, b.id}
            elif order is not None:
                superseded.add((a if order < 0 else b).id)
        if clash:
            disputed |= clash
            conflicts.append(FactConflict(stable_id("con", *key), key[0], tuple(sorted(clash))))
    for f in facts:
        f.status = "disputed" if f.id in disputed else "superseded" if f.id in superseded else "active"
    return conflicts


def _compatible(kind: str, a: Fact, b: Fact, nested: Callable[[str, str], bool]) -> bool:
    if kind == "polarity":
        return a.polarity == b.polarity
    if kind == "inverse_functional":
        return a.subject_id == b.subject_id
    if a.literal is not None and b.literal is not None:  # "2010" and "2010-05" agree
        return a.literal.startswith(b.literal) or b.literal.startswith(a.literal)
    return a.object_id == b.object_id or nested(a.object_id or "", b.object_id or "")
